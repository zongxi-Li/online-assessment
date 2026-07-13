const ROUTE_ASSET_RELOAD_KEY = 'admin-route-asset-reload'

export function isRouteAssetLoadError(error) {
  const reason = error?.reason || error
  const message = String(reason?.message || reason || '')
  return /dynamically imported module|failed to fetch dynamically imported module|error loading dynamically imported module|loading chunk|chunk load failed|css chunk load failed|failed to load module script|module script failed|importing a module script|expected a javascript-or-wasm module script/i.test(message)
}

export function reloadForRouteAssetOnce(target) {
  const path = target || window.location.pathname + window.location.search + window.location.hash
  if (sessionStorage.getItem(ROUTE_ASSET_RELOAD_KEY) === path) return false
  sessionStorage.setItem(ROUTE_ASSET_RELOAD_KEY, path)
  window.location.assign(path)
  return true
}

export function clearRouteAssetReloadState() {
  sessionStorage.removeItem(ROUTE_ASSET_RELOAD_KEY)
}

export function installRouteAssetRecovery() {
  window.addEventListener('vite:preloadError', (event) => {
    event.preventDefault()
    reloadForRouteAssetOnce()
  })

  window.addEventListener('unhandledrejection', (event) => {
    if (!isRouteAssetLoadError(event.reason)) return
    event.preventDefault()
    reloadForRouteAssetOnce()
  })

  window.addEventListener('error', (event) => {
    if (!isRouteAssetLoadError(event.error || event.message)) return
    event.preventDefault()
    reloadForRouteAssetOnce()
  })
}
