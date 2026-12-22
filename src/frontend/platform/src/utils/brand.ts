// @ts-strict-ignore
type BrandAssetKey =
    | "favicon"
    | "loginHeroLight"
    | "loginHeroDark"
    | "headerLogoLight"
    | "headerLogoDark";

const ABSOLUTE_URL_PATTERN = /^(https?:|data:|blob:|\/\/)/i;

// Built-in brand assets have stable paths and the deployed nginx marks /assets/
// as immutable for 30 days. Bump this when the files change so browsers that
// cached the old image at the same URL fetch the new one.
const BRAND_ASSET_CACHE_VERSION = "20261222";

function withBrandAssetCacheVersion(url = "") {
    if (!url.includes("/assets/bisheng/") || /[?&]v=/.test(url)) return url;
    return `${url}${url.includes("?") ? "&" : "?"}v=${BRAND_ASSET_CACHE_VERSION}`;
}

export function withBrandBaseUrl(url = "") {
    if (!url) return "";
    url = withBrandAssetCacheVersion(url);
    if (ABSOLUTE_URL_PATTERN.test(url)) return url;
    const baseUrl = (__APP_ENV__.BASE_URL || "").replace(/\/$/, "");
    if (baseUrl && (url === baseUrl || url.startsWith(`${baseUrl}/`))) return url;
    const normalizedUrl = url.startsWith("/") ? url : `/${url}`;
    return `${baseUrl}${normalizedUrl}`;
}

export function getBrandAssetUrl(key: BrandAssetKey, fallback: string) {
    const configuredUrl = window.BRAND_CONFIG?.assets?.[key]?.url || "";
    return withBrandBaseUrl(configuredUrl || fallback);
}

export function getBrandLoadingIconUrl() {
    return withBrandBaseUrl(
        window.BRAND_CONFIG?.URLLoadingIcon
        || window.BRAND_CONFIG?.loadingIcon
        || "",
    );
}
