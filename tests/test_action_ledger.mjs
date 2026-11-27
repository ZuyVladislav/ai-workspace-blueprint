import test from 'node:test';
import assert from 'node:assert/strict';
import os from 'node:os';
import path from 'node:path';
import { mkdtemp, rm } from 'node:fs/promises';
import { ActionLedgerError, createActionLedger } from '../patterns/action-ledger.mjs';

test('createActionLedger claims once and rejects replay with EEXIST fail-closed', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'awb-ledger-'));
  try {
    const ledger = createActionLedger({
      directory: dir,
      sessionId: 'session-abc',
      targetId: 'browser-tab-7',
    });

    const first = await ledger.claim('submit_order_42');
    assert.equal(first.state, 'claimed_do_not_replay');
    assert.equal(first.intent, 'submit_order_42');

    await assert.rejects(
      () => ledger.claim('submit_order_42'),
      (err) => err instanceof ActionLedgerError && err.code === 'action_already_claimed_no_retry'
    );

    // Different targetId in same directory is isolated by scope hash
    const otherTarget = createActionLedger({
      directory: dir,
      sessionId: 'session-abc',
      targetId: 'browser-tab-8',
    });
    const second = await otherTarget.claim('submit_order_42');
    assert.equal(second.state, 'claimed_do_not_replay');
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
