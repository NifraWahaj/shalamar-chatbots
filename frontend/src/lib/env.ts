/** Which build this is (frontend/.env.<mode>): development, staging or production. */
export const appEnv = import.meta.env.VITE_APP_ENV ?? 'development';

/** A banner on every page outside production, so test data is never mistaken for real. */
export const envLabel: string = import.meta.env.VITE_ENV_LABEL ?? '';
