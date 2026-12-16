export const money = (usd: number): string => `$${usd.toFixed(4)}`;

export const duration = (ms: number): string =>
  ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms.toFixed(0)} ms`;

export const when = (epochSeconds: number): string => new Date(epochSeconds * 1000).toLocaleString();
