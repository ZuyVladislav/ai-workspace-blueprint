import { mkdir, open } from 'node:fs/promises';
import path from 'node:path';
import { createHash } from 'node:crypto';

export class ActionLedgerError extends Error {
  constructor(code, message) {
    super(message || code);
    this.name = 'ActionLedgerError';
    this.code = code;
  }
}

/**
 * One immutable claim file per semantic intent, backed by O_CREAT | O_EXCL (`wx`) + fsync.
 * No automatic deletion, rekeying, or replay after a disconnect or restart.
 */
export function createActionLedger({ directory, sessionId, targetId }) {
  if (typeof directory !== 'string' || !path.isAbsolute(directory) || !sessionId || !targetId) {
    throw new TypeError('Absolute owned directory, sessionId, and targetId are required');
  }
  const scope = createHash('sha256')
    .update(JSON.stringify([sessionId, targetId]))
    .digest('hex');

  return Object.freeze({
    scope,
    async claim(intentKey) {
      if (typeof intentKey !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,99}$/.test(intentKey)) {
        throw new TypeError('Stable semantic intent key required (lowercase alphanumeric, _, -)');
      }
      await mkdir(directory, { recursive: true });
      const digest = createHash('sha256')
        .update(JSON.stringify([scope, intentKey]))
        .digest('hex');
      const filePath = path.join(directory, `${digest}.json`);

      let handle;
      try {
        handle = await open(filePath, 'wx');
      } catch (error) {
        if (error && error.code === 'EEXIST') {
          throw new ActionLedgerError(
            'action_already_claimed_no_retry',
            `Intent "${intentKey}" was already claimed; verify state instead of replaying.`
          );
        }
        throw error;
      }

      const record = {
        version: 1,
        scope,
        intent: intentKey,
        state: 'claimed_do_not_replay',
        claimedAt: new Date().toISOString(),
      };
      try {
        await handle.writeFile(JSON.stringify(record, null, 2) + '\n', 'utf8');
        await handle.sync();
      } finally {
        await handle.close();
      }
      return { ...record, path: filePath };
    },
  });
}
