import brandDefaults from './brandDefaults.json';

/**
 * Brand name used until the backend brand config arrives. Mirrors the shared
 * locale copy (`packages/locales/src/shared/*` → `defaultBrandName`); it stays
 * in JSON so no hardcoded Chinese literal is added to linted source (ledger #28).
 */
export const DEFAULT_BRAND_NAME: { zh: string; en: string } = brandDefaults.brandName;
