// Что отправим в Claude. Модель, потолок токенов и инструмент ставим здесь, а не берём из запроса как есть:
// только Opus 5.5 / Sonnet 5.5, не больше 16000 токенов ответа, ответ — только инструментом report или remarks.
const b = $input.first().json.body || {};
const req = b.body || {};
const ALLOWED = ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'];   // haiku — тон комментариев (11.12, Аналитик шаг 6)
const model = ALLOWED.includes(req.model) ? req.model : 'claude-sonnet-5-5';
const max_tokens = Math.min(16000, Math.max(1000, Number(req.max_tokens) || 8000));
// system — строка или (11.12, шаг 10) блоки с кэшем: инструкция бота для Haiku держится в кэше час (cache_control ttl 1h)
const system = Array.isArray(req.system)
  ? req.system.slice(0, 2).map(x => Object.assign({ type: 'text', text: String((x && x.text) || '').slice(0, 30000) },
      x && x.cache_control ? { cache_control: { type: 'ephemeral', ttl: x.cache_control.ttl === '1h' ? '1h' : '5m' } } : {})).filter(x => x.text)
  : String(req.system || '').slice(0, 30000);
const messages = (Array.isArray(req.messages) ? req.messages : []).slice(0, 1)
  .map(m => ({ role: 'user', content: String((m && m.content) || '').slice(0, 300000) })).filter(m => m.content);
const tools = (Array.isArray(req.tools) ? req.tools : []).filter(t => t && (t.name === 'report' || t.name === 'remarks' || t.name === 'tones' || t.name === 'emotions' || t.name === 'intent') && t.input_schema)   // intent — выбор команды бота (11.12, Аналитик шаг 10)
   // emotions — эмоция заголовков (11.12, Аналитик шаг 9).slice(0, 1);
if (!system || !system.length || !messages.length || !tools.length) throw new Error('Пустой запрос: нужны system, messages и инструмент report или remarks');
return [{ json: {
  episode_id: String(b.episode_id || '').slice(0, 120), purpose: String(b.purpose || '').slice(0, 40),
  // 02.01.27 (задача 101): Haiku 5.5 по умолчанию размышляет, и размышления входят в потолок: эмоции заголовков каждую ночь съедали его целиком, и ответа не было. Разметке размышления не нужны
  body: Object.assign({ model, max_tokens, system, messages, tools, tool_choice: { type: 'auto' } }, model === 'claude-haiku-5-5' ? { thinking: { type: 'disabled' } } : {})
} }];
