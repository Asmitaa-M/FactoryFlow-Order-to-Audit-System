// Exact decimal arithmetic for on-screen previews (BigInt, never floating point).
// The server recalculates every figure; these are only shown before saving.
const SCALE = 10_000n;

function scaled(value: string): bigint | null {
  const match = /^\s*(\d{1,12})(?:\.(\d{0,4}))?\s*$/.exec(value);
  return match ? BigInt(match[1]) * SCALE + BigInt((match[2] ?? "").padEnd(4, "0")) : null;
}
const toText = (paise: bigint) => `${paise / 100n}.${String(paise % 100n).padStart(2, "0")}`;

/** quantity x factor x rate, rounded half-up to the paisa. Returns null while input is incomplete. */
export function amount(quantity: string, rate: string, factor = "1"): string | null {
  const q = scaled(quantity), r = scaled(rate), f = scaled(factor);
  if (q === null || r === null || f === null) return null;
  const divisor = (SCALE * SCALE * SCALE) / 100n;
  return toText((q * r * f + divisor / 2n) / divisor);
}

export function sum(values: (string | null)[]): string {
  return toText(values.reduce((total, v) => total + (v ? (scaled(v) ?? 0n) / 100n : 0n), 0n));
}
