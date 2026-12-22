-- 装修工程造价工作台 · 云同步状态表
-- 一个同步码(code)对应一份完整的工作台状态，手机和电脑填同一个码即可共享。
-- 初始化命令：
--   npx wrangler d1 execute decoration-costing-workbench --file=./schema.sql --remote

CREATE TABLE IF NOT EXISTS workbench_state (
  code       TEXT PRIMARY KEY,
  data       TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);

-- 便于后续统计 / 清理长期不用的同步码
CREATE INDEX IF NOT EXISTS idx_workbench_state_updated_at
  ON workbench_state(updated_at);
