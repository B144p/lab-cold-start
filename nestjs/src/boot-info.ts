import { randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';

// Asks the kernel when this process started, so Node's own boot and the imports
// are counted too. /proc/uptime and starttime are both relative to the kernel
// boot; starttime is in ticks of 1/100 s.
function processStartedAt(): number {
  const stat = readFileSync('/proc/self/stat', 'utf8');
  const uptime = readFileSync('/proc/uptime', 'utf8');
  const now = Date.now();
  // The process name may contain spaces, so count fields after the last ")".
  const ticks = Number(stat.slice(stat.lastIndexOf(')') + 2).split(' ')[19]);
  return Math.round(now - Number(uptime.split(' ')[0]) * 1000 + ticks * 10);
}

export const bootInfo = {
  app: 'nestjs',
  bootId: randomBytes(8).toString('hex'),
  processStartedAt: processStartedAt(),
  dbStartAt: 0,
  dbReadyAt: 0,
  readyAt: 0,
};
