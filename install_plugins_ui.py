#!/usr/bin/env python3
"""Safely upgrades the Plugins tab in static/control.html.

Run from the AI Assistant Platform project root:
    python3 install_plugins_ui.py

A timestamped backup is created. Only the Plugins HTML pane and its JS block
are replaced; the other tabs and backend files are left unchanged.
"""
from pathlib import Path
from datetime import datetime
import re
import sys

TARGET = Path("static/control.html")

NEW_PANE = r"""
    <div class="cc-pane" id="pane-plugins">
      <p class="lead">Центр управления интеграциями. Подключайте внешние сервисы к нужным AI-агентам.</p>
      <div class="token-row">
        <input class="fi" type="password" id="plgToken" placeholder="Токен администратора плагинов" autocomplete="off">
        <button class="btn ghost" id="plgSaveToken" type="button">Сохранить токен</button>
      </div>
      <div class="msg-line" id="plgMsg" role="status"></div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:15px;flex-wrap:wrap;margin-top:30px">
        <div><h3 style="margin:0">Каталог плагинов</h3><p class="sub" style="margin:6px 0 0;opacity:1;transform:none">REST API и MCP-интеграции</p></div>
        <button class="btn" id="plgAdd" type="button">+ Добавить плагин</button>
      </div>
      <div class="plg-grid" id="plgGrid"></div>
      <div class="panel" id="plgFormPanel" hidden style="margin-top:26px">
        <h3>Создание плагина</h3>
        <p class="sub" style="margin:6px 0 18px;opacity:1;transform:none">Секреты сохраняются отдельно в зашифрованном хранилище сервера.</p>
        <div class="form-grid">
          <input class="fi" id="plgId" placeholder="Уникальный ID, например weather-api" maxlength="64">
          <input class="fi" id="plgName" placeholder="Название плагина" maxlength="120">
          <input class="fi full" id="plgDescription" placeholder="Описание" maxlength="1000">
          <select class="fi" id="plgProtocol"><option value="rest">REST API</option><option value="mcp_http">MCP HTTP</option></select>
          <select class="fi" id="plgAuth"><option value="none">Без авторизации</option><option value="api_key">API Key</option><option value="oauth2">OAuth 2.0</option></select>
          <input class="fi full" id="plgUrl" placeholder="Полный API URL (https://...)">
          <div id="plgRestFields" class="full">
            <h4>REST-инструмент</h4>
            <input class="fi full" id="plgToolName" placeholder="Имя инструмента, например get_weather" maxlength="64">
            <input class="fi full" id="plgToolDescription" placeholder="Что делает инструмент">
            <input class="fi full" id="plgToolPath" placeholder="Путь, например /weather">
            <select class="fi full" id="plgToolMethod"><option>GET</option><option>POST</option><option>PUT</option><option>PATCH</option><option>DELETE</option></select>
            <label class="sub" style="display:flex;gap:9px;align-items:center;opacity:1;transform:none;margin:10px 0"><input type="checkbox" id="plgReadOnly" checked> Только чтение (безопасный запрос)</label>
          </div>
          <div id="plgOAuthFields" class="full" hidden>
            <h4>Настройки OAuth 2.0</h4>
            <input class="fi full" id="plgClientId" placeholder="OAuth Client ID">
            <input class="fi full" id="plgClientSecret" type="password" placeholder="OAuth Client Secret">
            <input class="fi full" id="plgAuthUrl" placeholder="Authorization URL">
            <input class="fi full" id="plgTokenUrl" placeholder="Token URL">
            <input class="fi full" id="plgScopes" placeholder="Scopes через пробел">
          </div>
          <div id="plgApiKeyFields" class="full" hidden>
            <h4>Настройки API Key</h4>
            <input class="fi full" id="plgSecret" type="password" placeholder="API Key">
            <input class="fi full" id="plgHeader" value="Authorization" placeholder="Имя HTTP-заголовка">
            <input class="fi full" id="plgPrefix" value="Bearer " placeholder="Префикс (например Bearer )">
          </div>
          <div class="full">
            <h4>Доступ агентов</h4>
            <p class="sub" style="margin:4px 0 12px;opacity:1;transform:none">Выберите агентов, которым разрешено использовать плагин.</p>
            <div id="plgAgents" class="sk-list"></div>
          </div>
          <div class="full" style="display:flex;gap:10px;flex-wrap:wrap">
            <button class="btn" id="plgCreate" type="button">Создать плагин</button>
            <button class="btn ghost" id="plgCancel" type="button">Отмена</button>
          </div>
        </div>
      </div>
      <h3 style="margin-top:38px">Журнал вызовов</h3>
      <div class="sk-list" id="plgCalls"><div class="sub">Журнал загрузится после ввода токена администратора.</div></div>
      <h3 style="margin-top:30px">Ожидают подтверждения</h3>
      <div class="sk-list" id="plgPending"><div class="sub">Backend пока не предоставляет API списка ожидающих действий. Для этого раздела потребуется отдельное дополнение backend.</div></div>
    </div>
"""

NEW_JS = r"""// ----- Плагины: каталог, создание, авторизация и журнал -----
function adminHeaders(){
  const t = sessionStorage.getItem('plg_token') || '';
  return t ? {'X-Plugin-Admin-Token': t} : {};
}
async function pluginRequest(url, options = {}){
  const headers = Object.assign({'Content-Type':'application/json'}, adminHeaders(), options.headers || {});
  const response = await fetch(url, Object.assign({}, options, {headers}));
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Ошибка HTTP ${response.status}`);
  return data;
}
function pluginMessage(message, isError=false){
  $('plgMsg').textContent = message;
  $('plgMsg').style.color = isError ? 'var(--coral)' : 'var(--mint)';
}
$('plgSaveToken').onclick = () => {
  const token = $('plgToken').value.trim();
  if (!token){ pluginMessage('Введите токен администратора.', true); return; }
  sessionStorage.setItem('plg_token', token);
  pluginMessage('Токен сохранён до закрытия вкладки браузера.');
  loadPlugins();
};
$('plgToken').value = sessionStorage.getItem('plg_token') || '';

function togglePluginAuthFields(){
  const auth = $('plgAuth').value;
  $('plgApiKeyFields').hidden = auth !== 'api_key';
  $('plgOAuthFields').hidden = auth !== 'oauth2';
}
$('plgAuth').addEventListener('change', togglePluginAuthFields);
$('plgProtocol').addEventListener('change', () => {
  $('plgRestFields').hidden = $('plgProtocol').value !== 'rest';
});

$('plgAdd').onclick = async () => {
  $('plgFormPanel').hidden = false;
  $('plgFormPanel').scrollIntoView({behavior:'smooth', block:'start'});
  await loadPluginAgents();
};
$('plgCancel').onclick = () => { $('plgFormPanel').hidden = true; };

async function loadPluginAgents(){
  const box = $('plgAgents');
  box.innerHTML = '<div class="sub">Загрузка списка агентов…</div>';
  try {
    const data = await fetch('/api/agents').then(r => r.json());
    box.innerHTML = '';
    (data.agents || []).forEach(agent => {
      const row = document.createElement('label');
      row.className = 'sk';
      row.style.cursor = 'pointer';
      row.innerHTML = `<span><input type="checkbox" value="${esc(agent.name)}" style="accent-color:var(--mint);margin-right:10px"><b>${esc(agent.title || agent.name)}</b><span class="d">${esc(agent.description || '')}</span></span>`;
      box.appendChild(row);
    });
    if (!box.children.length) box.textContent = 'Агенты не найдены.';
  } catch(err){ box.textContent = err.message; }
}
function selectedPluginAgents(){
  return [...$('plgAgents').querySelectorAll('input[type=checkbox]:checked')].map(x => x.value);
}

$('plgCreate').onclick = async () => {
  const id = $('plgId').value.trim().toLowerCase();
  const name = $('plgName').value.trim();
  const description = $('plgDescription').value.trim();
  const protocol = $('plgProtocol').value;
  const auth_type = $('plgAuth').value;
  const agents = selectedPluginAgents();
  const url = $('plgUrl').value.trim();
  if (!id || !name || !description || !url){ pluginMessage('Заполните ID, название, описание и API URL.', true); return; }
  if (!agents.length){ pluginMessage('Выберите хотя бы одного агента.', true); return; }

  let config = {}, auth = {};
  if (protocol === 'rest'){
    const toolName = $('plgToolName').value.trim();
    const path = $('plgToolPath').value.trim();
    if (!toolName || !path.startsWith('/')){ pluginMessage('Для REST укажите имя инструмента и путь, начинающийся с /.', true); return; }
    config = {
      base_url:url, health_path:'',
      tools:[{
        name:toolName,
        description:$('plgToolDescription').value.trim() || toolName,
        method:$('plgToolMethod').value,
        path, keywords:[],
        input_schema:{type:'object',properties:{}},
        read_only:$('plgReadOnly').checked
      }]
    };
  } else {
    config = {endpoint:url, tool_keywords:{}};
  }

  if (auth_type === 'api_key'){
    auth = {header_name:$('plgHeader').value.trim() || 'Authorization', prefix:$('plgPrefix').value};
    if (!$('plgSecret').value){ pluginMessage('Введите API Key.', true); return; }
  } else if (auth_type === 'oauth2'){
    auth = {
      client_id:$('plgClientId').value.trim(),
      authorization_url:$('plgAuthUrl').value.trim(),
      token_url:$('plgTokenUrl').value.trim(),
      scopes:$('plgScopes').value.trim().split(/\s+/).filter(Boolean)
    };
    if (!auth.client_id || !auth.authorization_url || !auth.token_url){ pluginMessage('Заполните OAuth Client ID, Authorization URL и Token URL.', true); return; }
  }

  const button = $('plgCreate'); button.disabled = true;
  try {
    await pluginRequest('/api/plugins', {method:'POST', body:JSON.stringify({id,name,description,protocol,auth_type,agents,config,auth})});
    if (auth_type === 'api_key'){
      await pluginRequest(`/api/plugins/${encodeURIComponent(id)}/secret`, {method:'PUT', body:JSON.stringify({name:'api_key',value:$('plgSecret').value})});
    } else if (auth_type === 'oauth2' && $('plgClientSecret').value){
      await pluginRequest(`/api/plugins/${encodeURIComponent(id)}/secret`, {method:'PUT', body:JSON.stringify({name:'oauth_client_secret',value:$('plgClientSecret').value})});
    }
    $('plgFormPanel').hidden = true;
    ['plgId','plgName','plgDescription','plgUrl','plgToolName','plgToolDescription','plgToolPath','plgSecret','plgClientId','plgClientSecret','plgAuthUrl','plgTokenUrl','plgScopes'].forEach(k => $(k).value='');
    pluginMessage('Плагин создан. Нажмите «Проверить» или «Подключить».');
    await loadPlugins();
  } catch(err){ pluginMessage(err.message, true); }
  finally { button.disabled = false; }
};

async function plgAction(id, action){
  try {
    if (action === 'delete' && !confirm('Удалить плагин и его настройки?')) return;
    const endpoint = action === 'delete'
      ? `/api/plugins/${encodeURIComponent(id)}`
      : action === 'oauth'
        ? `/api/plugins/${encodeURIComponent(id)}/oauth/start`
        : `/api/plugins/${encodeURIComponent(id)}/${action}`;
    const result = await pluginRequest(endpoint, {method:action==='delete'?'DELETE':'POST'});
    if (action === 'oauth'){
      if (!result.authorization_url) throw new Error('OAuth URL не получен.');
      location.href = result.authorization_url;
      return;
    }
    pluginMessage(action === 'check' ? 'Проверка соединения выполнена.' : 'Операция выполнена.');
    await loadPlugins();
  } catch(err){ pluginMessage(err.message, true); }
}

async function loadPlugins(){
  const grid = $('plgGrid');
  grid.innerHTML = '<div class="sub">Загрузка каталога…</div>';
  try {
    const data = await fetch('/api/plugins').then(r => r.json());
    const plugins = data.plugins || [];
    grid.innerHTML = '';
    if (!plugins.length) grid.innerHTML = '<div class="sub">Плагинов пока нет. Нажмите «Добавить плагин».</div>';
    plugins.forEach(p => {
      const card = document.createElement('div');
      card.className = 'plg';
      const status = p.connected ? 'Подключён' : (p.enabled ? 'Включён' : 'Отключён');
      card.innerHTML = `<div class="nm">${esc(p.name)}</div>
        <div class="d">${esc(p.description)}</div>
        <div class="d">Тип: ${esc(p.protocol)} · Авторизация: ${esc(p.auth_type)}</div>
        <div class="d">Агенты: ${esc((p.agents||[]).join(', ') || 'не назначены')}</div>
        <span class="st ${p.connected ? 'ok' : ''}">${status}</span>
        <div class="btns">
          <button class="btn ghost" data-a="check" type="button">Проверить</button>
          <button class="btn" data-a="${p.connected ? 'disconnect' : 'connect'}" type="button">${p.connected ? 'Отключить' : 'Подключить'}</button>
          ${p.auth_type==='oauth2' ? '<button class="btn ghost" data-a="oauth" type="button">OAuth</button>' : ''}
          <button class="btn ghost" data-a="delete" type="button">Удалить</button>
        </div>`;
      card.querySelectorAll('[data-a]').forEach(b => b.onclick = () => plgAction(p.id,b.dataset.a));
      grid.appendChild(card);
    });
    await loadPluginCalls();
  } catch(err){ grid.textContent = err.message; }
}
async function loadPluginCalls(){
  const box = $('plgCalls');
  try {
    const data = await pluginRequest('/api/plugins/calls?limit=50');
    box.innerHTML = '';
    const calls = data.calls || [];
    if (!calls.length){ box.innerHTML = '<div class="sub">Вызовов пока нет.</div>'; return; }
    calls.forEach(call => {
      const row = document.createElement('div');
      row.className = 'sk';
      row.textContent = `${call.plugin_id} · ${call.agent} · ${call.tool_name} · ${call.status} · ${call.created_at}`;
      box.appendChild(row);
    });
  } catch(err){ box.textContent = err.message; }
}
togglePluginAuthFields();
"""

def main():
    if not TARGET.exists():
        print("Не найден static/control.html. Запустите скрипт из корня проекта.")
        sys.exit(1)
    original = TARGET.read_text(encoding="utf-8")
    pane_pattern = re.compile(
        r'(?ms)^[ \t]*<div class="cc-pane" id="pane-plugins">.*?^[ \t]*</div>(?=\s*</section>)'
    )
    pane_match = pane_pattern.search(original)
    if not pane_match:
        print("Не удалось однозначно найти HTML-блок pane-plugins. Файл не изменён.")
        sys.exit(2)
    js_pattern = re.compile(
        r'(?ms)^// ----- Плагины -----.*?(?=^// ----- Обучение агента -----)'
    )
    js_match = js_pattern.search(original)
    if not js_match:
        print("Не удалось найти JavaScript-блок плагинов. Файл не изменён.")
        sys.exit(3)

    backup = TARGET.with_name(f"control.html.backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
    backup.write_text(original, encoding="utf-8")
    updated = original[:pane_match.start()] + NEW_PANE + original[pane_match.end():]
    js_match = js_pattern.search(updated)
    if not js_match:
        print("Не удалось найти JS-блок после подготовки. Исходник сохранён в backup.")
        sys.exit(4)
    updated = updated[:js_match.start()] + NEW_JS + "\n\n" + updated[js_match.end():]
    TARGET.write_text(updated, encoding="utf-8")
    print("Готово: static/control.html обновлён.")
    print(f"Резервная копия: {backup}")
    print("Остальные вкладки и backend-файлы не изменялись.")
    print("Примечание: список ожидающих подтверждения требует отдельного API backend.")

if __name__ == "__main__":
    main()
