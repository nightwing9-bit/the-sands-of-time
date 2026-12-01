import { z } from 'zod';

export const port = z.number().int().min(1024).max(65535);
export const project = z.string().regex(/^[a-z0-9][a-z0-9_-]{0,62}$/);
const loopbackRoot = /^http:\/\/(?:localhost|127\.0\.0\.1):([1-9][0-9]{0,4})\/$/;
export const localUrl = z.string().regex(loopbackRoot).refine(value => {
  const match = loopbackRoot.exec(value);
  return match?.[0] === value && port.safeParse(Number(match[1])).success;
}, 'Use an HTTP loopback root on localhost or 127.0.0.1 with a port from 1024 to 65535.');

export const target = z.discriminatedUnion('path', [
  z.strictObject({ path: z.literal('fresh') }),
  z.strictObject({ path: z.literal('borrowed'), project, url: localUrl, allowBorrow: z.boolean().optional() }),
]);
