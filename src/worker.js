/**
 * 装修工程造价工作台 · 云同步 API
 *
 * 只处理 /api/* 请求；其余请求由 Workers Static Assets 直接提供静态文件
 * （见 wrangler.jsonc 的 assets.run_worker_first）。
 *
 * GET  /api/state?code=xxx          读取该同步码对应的完整状态
 * PUT  /api/state?code=xxx          上传完整状态，带 baseRev 做乐观并发控制
 * GET  /api/state?code=xxx&ping=1   健康检查
 */

const CODE_RE = /^[A-Za-z0-9_-]{4,64}$/;
const MAX_BYTES = 2 * 1024 * 1024; // 2 MB，防止异常大包

function json(body, status) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store'
    }
  });
}

function bad(message, status) {
  return json({ error: message }, status || 400);
}

function validCode(code) {
  return typeof code === 'string' && CODE_RE.test(code);
}

function isState(data) {
  return !!data && typeof data === 'object' && !Array.isArray(data) &&
    Array.isArray(data.items) && Array.isArray(data.projects) &&
    !!data.cfg && typeof data.cfg === 'object';
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    // 理论上只有 /api/* 会进到这里，兜底再判断一次
    if (!url.pathname.startsWith('/api/')) {
      return bad('未知接口', 404);
    }
    if (url.pathname !== '/api/state') {
      return bad('未知接口', 404);
    }

    const code = url.searchParams.get('code') || '';
    if (!validCode(code)) {
      return bad('同步码格式不对：需 4–64 位字母、数字、下划线或连字符', 400);
    }

    if (request.method === 'GET' && url.searchParams.get('ping') === '1') {
      return json({ ok: true, service: 'zj-workbench-state' });
    }

    try {
      if (request.method === 'GET') {
        const row = await env.DB.prepare(
          'SELECT data, updated_at FROM workbench_state WHERE code = ?'
        ).bind(code).first();

        if (!row) return bad('云端还没有这份数据', 404);

        let data;
        try {
          data = JSON.parse(row.data);
        } catch (e) {
          return bad('云端数据损坏', 500);
        }
        return json({ data: data, updated_at: row.updated_at });
      }

      if (request.method === 'PUT') {
        const len = Number(request.headers.get('content-length') || 0);
        if (len > MAX_BYTES) return bad('数据太大', 413);

        let body;
        try {
          body = await request.json();
        } catch (e) {
          return bad('请求体不是合法 JSON', 400);
        }

        const data = body && body.data;
        const baseRev = Number(body && body.baseRev) || 0;

        if (!isState(data)) {
          return bad('数据结构不符合工作台状态格式', 400);
        }

        const serialized = JSON.stringify(data);
        if (serialized.length > MAX_BYTES) return bad('数据太大', 413);

        const current = await env.DB.prepare(
          'SELECT updated_at FROM workbench_state WHERE code = ?'
        ).bind(code).first();

        const currentRev = current ? Number(current.updated_at) || 0 : 0;

        // 云端比客户端已知版本新：交给用户决定用哪一份，绝不静默覆盖
        if (currentRev > baseRev) {
          const remote = await env.DB.prepare(
            'SELECT data, updated_at FROM workbench_state WHERE code = ?'
          ).bind(code).first();
          let remoteData = {};
          try {
            remoteData = JSON.parse(remote.data);
          } catch (e) {
            return bad('云端数据损坏', 500);
          }
          return json({
            error: 'conflict',
            data: remoteData,
            updated_at: remote.updated_at
          }, 409);
        }

        // 用服务端时间做版本号，并强制严格递增，避免客户端时钟不准
        const now = Math.max(Date.now(), baseRev + 1, currentRev + 1);

        await env.DB.prepare(
          'INSERT INTO workbench_state (code, data, updated_at) VALUES (?, ?, ?) ' +
          'ON CONFLICT(code) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at'
        ).bind(code, serialized, now).run();

        return json({ ok: true, updated_at: now });
      }

      return bad('只支持 GET / PUT', 405);
    } catch (e) {
      const msg = e && e.message ? e.message : '未知错误';
      return bad('云端数据库暂时不可用：' + msg, 500);
    }
  }
};
