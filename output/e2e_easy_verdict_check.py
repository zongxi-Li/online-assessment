"""E2E: EASY 二选一真实链路验证 - 统计"判定为不合格"出现率。

流程: 登录 → 建任务 → 上传 PDF → V2 视觉解析 → 轮询解析状态 → 列 V2 知识块 → batch-confirm → EASY 生成 → 统计。
用法: python output/e2e_easy_verdict_check.py [--max-candidates 40]
"""

import argparse
import asyncio
import sys
import time

import httpx

BASE = "http://localhost:8000/api"
PDF = r"C:\Users\LZX\Desktop\question glm5.2\test\测试样例01_B17城市通勤双肩包_检验指导书.pdf"


def _data(resp: httpx.Response):
    payload = resp.json()
    if payload.get("code") != 0:
        raise RuntimeError(f"API error {resp.status_code}: {payload.get('message')} {payload.get('detail')}")
    return payload.get("data")


async def main(max_candidates: int) -> None:
    async with httpx.AsyncClient(timeout=120.0) as client:
        # 1. 登录
        login = await client.post(f"{BASE}/auth/login", json={"username": "demo_manager", "password": "demo123456"})
        token = _data(login)["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. 找第一个车间
        workshops = _data(await client.get(f"{BASE}/workshops", headers=headers))
        workshop_id = workshops[0]["id"]
        print(f"[1] workshop: {workshop_id}")

        # 3. 建出题任务
        task = _data(await client.post(f"{BASE}/question-generation-tasks", json={"workshop_id": workshop_id}, headers=headers))
        task_id = task["id"]
        print(f"[2] task: {task_id}")

        # 4. 上传 PDF
        with open(PDF, "rb") as fh:
            upload = await client.post(
                f"{BASE}/question-generation-tasks/{task_id}/documents",
                headers=headers,
                files={"file": ("测试样例01_B17城市通勤双肩包_检验指导书.pdf", fh, "application/pdf")},
            )
        doc = _data(upload)
        document_id = doc["id"]
        print(f"[3] document: {document_id} ({doc.get('status')})")

        # 5. 触发 V2 视觉解析
        parse_resp = _data(
            await client.post(
                f"{BASE}/source-documents/{document_id}/parse-v2",
                json={"mode": "auto", "enable_visual": True, "force_reparse": False},
                headers=headers,
            )
        )
        parse_task_id = parse_resp.get("id") or parse_resp.get("task_id")
        print(f"[4] V2 parse task: {parse_task_id}, executor: {parse_resp.get('metadata', {}).get('parse_executor')}")

        # 6. 轮询解析状态直到完成
        final_status = None
        for _ in range(240):
            await asyncio.sleep(3)
            detail = _data(await client.get(f"{BASE}/source-documents/parse-tasks/{parse_task_id}", headers=headers))
            final_status = detail.get("status")
            progress = detail.get("progress_percent")
            stage = detail.get("current_stage_label")
            if final_status in {"COMPLETED", "SUCCEEDED", "FAILED", "CANCELLED"}:
                print(f"[5] parse final: status={final_status} stage={stage}")
                break
            if _ % 10 == 0:
                print(f"    ... parse: {final_status} {progress}% {stage}")
        if final_status not in {"COMPLETED", "SUCCEEDED"}:
            raise RuntimeError(f"V2 parse did not complete: {final_status}")

        # 7. 列出 V2 知识块并 batch-confirm
        all_blocks = []
        for page in range(1, 30):
            rows = _data(
                await client.get(
                    f"{BASE}/source-documents/{document_id}/knowledge-blocks",
                    params={"page": page, "page_size": 200},
                    headers=headers,
                )
            )
            items = rows.get("items") or []
            all_blocks.extend(items)
            if len(all_blocks) >= (rows.get("total") or 0):
                break
        print(f"[6] V2 knowledge blocks: total={len(all_blocks)}")
        review_blocks = [b for b in all_blocks if b.get("status") in {"PENDING_REVIEW", "DRAFT"}]
        confirmed = [b for b in all_blocks if b.get("status") == "CONFIRMED"]
        print(f"    pending_review={len(review_blocks)} confirmed={len(confirmed)}")
        if review_blocks:
            block_ids = [b["id"] for b in review_blocks]
            confirm_resp = _data(
                await client.post(
                    f"{BASE}/source-documents/{document_id}/knowledge-blocks/batch-confirm",
                    json={"block_ids": block_ids},
                    headers=headers,
                )
            )
            print(f"[7] batch-confirm: {confirm_resp.get('confirmed')}")
            confirmed = [b for b in all_blocks if b.get("status") == "CONFIRMED"] or confirm_resp.get("items")
        if not confirmed:
            raise RuntimeError("no confirmed V2 knowledge blocks")
        confirmed_ids = [b["id"] for b in confirmed]
        print(f"    confirmed block ids: {len(confirmed_ids)}")

        # 8. EASY 二选一生成
        body = {
            "knowledge_block_ids": confirmed_ids,
            "generation_mode": "TEXT_BINARY_SINGLE",
            "question_types": ["single_choice"],
            "option_count": 2,
            "max_candidates": max_candidates,
            "difficulty": "EASY",
        }
        print(f"[8] generating {max_candidates} EASY candidates...")
        started = time.time()
        result = _data(
            await client.post(
                f"{BASE}/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
                json=body,
                headers=headers,
            )
        )
        elapsed = int(time.time() - started)
        stats = result.get("binary_verdict_stats")
        created_candidates = result.get("created") or []
        print(f"[9] generation done in {elapsed}s")
        print(f"    generated_count={result.get('generated_count')} "
              f"failed={result.get('failed_count')} skipped={result.get('skipped_count')}")
        print(f"    binary_verdict_stats={stats}")

        # 10. 抽样展示已通过候选题
        print("\n--- 抽样（前 8 题，含题号/题干/选项/答案） ---")
        shown = 0
        for cand in created_candidates:
            if cand.get("validation_status") != "PASSED":
                continue
            stem = cand.get("stem", "")
            options = cand.get("options") or []
            answers = cand.get("correct_answers") or []
            print(f"Q: {stem}")
            for opt in options:
                mark = "√" if opt.get("key") in answers else " "
                print(f"  {mark} {opt.get('key')}. {opt.get('content')}")
            shown += 1
            if shown >= 8:
                break

        verdict = stats or {}
        total = verdict.get("total") or 0
        with_verdict = verdict.get("with_verdict") or 0
        if total:
            ok = with_verdict / total < 0.25
            print(f"\n==> 验收: with_verdict={with_verdict}/{total} "
                  f"({verdict.get('verdict_ratio')}) < 25% => {'PASS' if ok else 'FAIL'}")
        else:
            print("\n==> 验收: 无通过候选题，无法统计")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-candidates", type=int, default=40)
    args = parser.parse_args()
    asyncio.run(main(args.max_candidates))
