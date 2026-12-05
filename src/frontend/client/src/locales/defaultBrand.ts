import sharedZhHans from './zh-Hans/shared.gen.json';

/**
 * Brand name shown before the backend brand config arrives. The copy lives in
 * the shared locale source (`packages/locales/src/shared`), so this module adds
 * no hardcoded Chinese literal to linted source (ledger #28).
 */
export const DEFAULT_BRAND_NAME: string = sharedZhHans.defaultBrandName;
