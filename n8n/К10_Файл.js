// PDF отчёта из Студии → файл для Telegram. Чат — только Алекса (что бы ни прислали).
const b = $input.first().json.body || {};
const pdf = String(b.pdf_b64 || '');
if (!pdf || pdf.length > 30000000) throw new Error('Нет PDF или он слишком большой');
const name = String(b.file_name || 'report.pdf').replace(/[\\/:*?"<>|]/g, ' ').slice(0, 100);
return [{ json: { chat_id: '6293812767', caption: String(b.caption || '').slice(0, 1000) },
  binary: { data: { data: pdf, mimeType: 'application/pdf', fileName: name.endsWith('.pdf') ? name : name + '.pdf', fileExtension: 'pdf' } } }];
