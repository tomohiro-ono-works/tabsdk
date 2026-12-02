import {spawn} from 'node:child_process';
import {isAbsolute, join, dirname, resolve, basename} from 'node:path';
import {tmpdir} from 'node:os';
import {mkdtemp, rm} from 'node:fs/promises';

export type Message = {type: 'applyConfig' | 'build' | 'excel' | 'importWorkbook'}
  | {type: 'buildYaml' | 'excelYaml'; text: string; validationError?: string}
  | {type: 'saveYaml'; name: string; text: string}
  | {type: 'notice'; text: string};

const yamlNames = new Set(['twbpatch_datasources.yaml', 'twbpatch_dashboard.yaml', 'twbpatch_kpi_tree.yaml']);

export function parseMessage(value: unknown): Message | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return;
  const item = value as Record<string, unknown>;
  const keys = Object.keys(item).sort().join(',');
  if (['applyConfig', 'build', 'excel', 'importWorkbook'].includes(String(item.type)) && keys === 'type') {
    return item as Message;
  }
  if (['buildYaml', 'excelYaml'].includes(String(item.type)) && ['text,type', 'text,type,validationError'].includes(keys)
    && typeof item.text === 'string' && Buffer.byteLength(item.text, 'utf8') <= 4 * 1024 * 1024
    && (keys === 'text,type' || (typeof item.validationError === 'string' && item.validationError.length <= 20000))) {
    return item as Message;
  }
  if (item.type === 'saveYaml' && keys === 'name,text,type' && typeof item.name === 'string'
    && yamlNames.has(item.name) && typeof item.text === 'string'
    && Buffer.byteLength(item.text, 'utf8') <= 4 * 1024 * 1024) return item as Message;
  if (item.type === 'notice' && keys === 'text,type' && typeof item.text === 'string'
    && item.text.length <= 10000) return item as Message;
}

export async function runBackend(python: string, request: Record<string, unknown>,
  signal?: AbortSignal): Promise<Record<string, unknown>> {
  if (!isAbsolute(python)) throw new Error('Python実行ファイルの絶対パスを設定してください。');
  if (signal?.aborted) throw new Error('処理をキャンセルしました。');
  const input = Buffer.from(JSON.stringify(request), 'utf8');
  if (input.length > 8 * 1024 * 1024) throw new Error('リクエストが大きすぎます。');
  const directory = await mkdtemp(join(tmpdir(), 'tabsdk-'));
  try {
  if (signal?.aborted) throw new Error('処理をキャンセルしました。');
  return await new Promise<Record<string, unknown>>((resolve, reject) => {
    // -I ignores PYTHONPATH and excludes the workspace/current directory from imports.
    const child = spawn(python, ['-I', '-X', 'utf8', '-m', 'twbpatch.vscode_backend'], {
      cwd: directory, shell: false, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'],
      env: {...process.env, TMP: directory, TEMP: directory, TMPDIR: directory}
    });
    const output: Buffer[] = [];
    let size = 0;
    let errors = '';
    let failure: Error | undefined;
    const abort = () => { failure = new Error('処理をキャンセルしました。'); child.kill(); };
    const timer = setTimeout(() => {
      failure = new Error('処理が120秒で完了しなかったため停止しました。'); child.kill();
    }, 120000);
    signal?.addEventListener('abort', abort, {once: true});
    const cleanup = () => { clearTimeout(timer); signal?.removeEventListener('abort', abort); };
    child.stdout.on('data', (chunk: Buffer) => {
      size += chunk.length;
      if (size > 32 * 1024 * 1024) {
        failure = new Error('Pythonの応答が32 MiBを超えたため停止しました。'); child.kill();
      } else output.push(chunk);
    });
    child.stderr.on('data', (chunk: Buffer) => {
      if (errors.length < 65536) errors += chunk.toString('utf8').slice(0, 65536 - errors.length);
    });
    child.once('error', error => { cleanup(); reject(new Error(`Pythonを起動できません: ${error.message}`)); });
    child.stdin.on('error', () => { /* Process failure is reported on close. */ });
    child.once('close', code => {
      cleanup();
      if (failure) { reject(failure); return; }
      try {
        const response = JSON.parse(Buffer.concat(output).toString('utf8'));
        if (!response || typeof response !== 'object') throw new Error('Invalid response');
        if (response.ok !== true || code !== 0) {
          reject(new Error(typeof response.error === 'string' ? response.error : errors || 'Python処理に失敗しました。'));
        } else if (!response.result || typeof response.result !== 'object' || Array.isArray(response.result)) {
          reject(new Error('Python応答の形式が不正です。'));
        } else resolve(response.result);
      } catch {
        reject(new Error('Pythonバックエンドを利用できません。Python 3.14.10以上の環境へ最新版のtwbpatchをpipで導入してください。'
          + (errors ? `\n${errors.slice(0, 2000)}` : '')));
      }
    });
    child.stdin.end(input);
  });
  } finally {
    // Only remove the directory created by this invocation, including on cancel.
    if (dirname(resolve(directory)) !== resolve(tmpdir()) || !basename(directory).startsWith('tabsdk-')) {
      throw new Error('一時フォルダーのパスが不正です。');
    }
    await rm(directory, {recursive: true, force: true, maxRetries: 3});
  }
}
