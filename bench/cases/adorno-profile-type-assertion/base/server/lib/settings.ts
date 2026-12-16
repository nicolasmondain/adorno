export interface Settings {
  theme: 'light' | 'dark';
  pageSize: number;
}

export const DEFAULT_SETTINGS: Settings = { theme: 'light', pageSize: 50 };

// The errors of a request body that patches the settings: empty when every key is a setting with a valid value.
export function validateSettings(body: unknown): string[] {
  if (typeof body !== 'object' || body === null) return ['the body must be an object'];
  const errors: string[] = [];
  for (const [key, value] of Object.entries(body)) {
    if (key === 'theme') {
      if (value !== 'light' && value !== 'dark') errors.push('theme must be light or dark');
    } else if (key === 'pageSize') {
      if (typeof value !== 'number' || !Number.isInteger(value) || value < 1 || value > 200) {
        errors.push('pageSize must be a whole number from 1 to 200');
      }
    } else {
      errors.push(`unknown setting: ${key}`);
    }
  }
  return errors;
}
