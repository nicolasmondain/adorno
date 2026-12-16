export type Flags = Record<string, boolean>;

// The flags of a JSON object: its boolean values, by name. Throws on text that is not a JSON object.
export function parseFlags(text: string): Flags {
  const parsed: unknown = JSON.parse(text);
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error('flags: expected a JSON object');
  }
  return Object.fromEntries(Object.entries(parsed).filter(([, value]) => typeof value === 'boolean'));
}

export function isEnabled(flags: Flags, name: string): boolean {
  return flags[name] === true;
}
