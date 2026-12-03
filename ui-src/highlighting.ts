import hljs from 'highlight.js/lib/core';
import bash from 'highlight.js/lib/languages/bash';
import c from 'highlight.js/lib/languages/c';
import cpp from 'highlight.js/lib/languages/cpp';
import csharp from 'highlight.js/lib/languages/csharp';
import css from 'highlight.js/lib/languages/css';
import go from 'highlight.js/lib/languages/go';
import ini from 'highlight.js/lib/languages/ini';
import java from 'highlight.js/lib/languages/java';
import javascript from 'highlight.js/lib/languages/javascript';
import json from 'highlight.js/lib/languages/json';
import markdown from 'highlight.js/lib/languages/markdown';
import powershell from 'highlight.js/lib/languages/powershell';
import python from 'highlight.js/lib/languages/python';
import rust from 'highlight.js/lib/languages/rust';
import sql from 'highlight.js/lib/languages/sql';
import typescript from 'highlight.js/lib/languages/typescript';
import verilog from 'highlight.js/lib/languages/verilog';
import xml from 'highlight.js/lib/languages/xml';
import yaml from 'highlight.js/lib/languages/yaml';

const grammars = {bash, c, cpp, csharp, css, go, ini, java, javascript, json, markdown,
  powershell, python, rust, sql, typescript, verilog, xml, yaml};
for (const [name, grammar] of Object.entries(grammars)) hljs.registerLanguage(name, grammar);
hljs.registerAliases(['mjs', 'cjs'], {languageName: 'javascript'});
hljs.registerAliases(['mts', 'cts'], {languageName: 'typescript'});
hljs.registerAliases(['svh', 'vh', 'v'], {languageName: 'verilog'});

const escapeCode = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const recent = new Map<string, string>();
let cachedChars = 0;

export function highlightCode(code: string, language: string): string {
  if (!language || !hljs.getLanguage(language) || code.length > 50000) return escapeCode(code);
  const key = language + '\0' + code;
  const previous = recent.get(key);
  if (previous !== undefined) {
    recent.delete(key);
    recent.set(key, previous);
    return previous;
  }
  const html = hljs.highlight(code, {language, ignoreIllegals: true}).value;
  cachedChars += key.length + html.length;
  while (recent.size && (recent.size >= 1024 || cachedChars > 2_000_000)) {
    const [oldKey, value] = recent.entries().next().value!;
    cachedChars -= oldKey.length + value.length;
    recent.delete(oldKey);
  }
  recent.set(key, html);
  return html;
}

// A multiline string/comment can span several diff rows. Reopen its escaped markup
// on the next row so the row backgrounds and syntax highlighting stay independent.
function coloredLines(lines: string[], language: string): string[] {
  if (!lines.length) return [];
  const open: string[] = [];
  return highlightCode(lines.join('\n'), language).split('\n').map(line => {
    const prefix = open.join('');
    for (const tag of line.match(/<span\b[^>]*>|<\/span>/g) || []) {
      if (tag === '</span>') open.pop();
      else open.push(tag);
    }
    return prefix + line + '</span>'.repeat(open.length);
  });
}

function fileLanguage(path: string): string {
  return path.trim().split(/[\\/]/).pop()?.split('.').at(-1)?.toLowerCase() || '';
}

type Command = { cmd: string; tool?: string; is_shell?: boolean };

export function highlightCommand({cmd, tool, is_shell}: Command): string {
  if (is_shell === false) {
    const name = cmd.match(/^\S+/)?.[0] || '';
    return '<span class="hljs-built_in">' + escapeCode(name) + '</span><span class="tool-argument">' +
      escapeCode(cmd.slice(name.length)) + '</span>';
  }
  const powershell = /^(?:pwsh|powershell)$/i.test(tool || '') ||
    /(?:^|[|;&]\s*)(?:\s*[A-Za-z]+-[A-Za-z]+\b|\s*\$[\w:]+\s*=)|\[(?:System\.|Console\])/i.test(cmd);
  return highlightCode(cmd, powershell ? 'powershell' : 'bash');
}

// DSH wraps file reads in metadata and prefixes source lines with their line numbers.
// Highlight the source together so multiline syntax survives those prefixes.
function highlightFileRead(output: string, path: string): string {
  const lines = output.split(/\r?\n/);
  const content = lines.indexOf('<content>');
  if (content < 0) return escapeCode(output);
  const source = lines.slice(content + 1).map(line => /^([ \t]*\d+:[ \t]?)(.*)$/.exec(line));
  const numbered = source.filter(match => match !== null).map(match => match[2]);
  const language = fileLanguage(path);
  const colored = /^(?:patch|diff)$/.test(language)
    ? diffRows(numbered.join('\n')).split('\n') : coloredLines(numbered, language);
  let index = 0;
  return lines.map((line, i) => {
    const match = source[i - content - 1];
    if (match) return '<span class="read-line-number">' + match[1] + '</span>' + colored[index++];
    if (i <= content || line === '</content>') return highlightCode(line, 'xml');
    return escapeCode(line);
  }).join('\n');
}

export function renderCommandOutput(command: Command, output: string): string {
  let html = escapeCode(output);
  let format = '';
  if (output.length <= 50000) {
    const read = command.tool === 'read' || /^read\s/.test(command.cmd);
    const path = read && /^<path>([^\r\n]+)<\/path>\r?$/m.exec(output);
    if (path) {
      format = ' file-read';
      html = highlightFileRead(output, path[1]);
    } else if (/^(?:diff --git [^\r\n]+|--- [^\r\n]+\r?\n\+\+\+ [^\r\n]+|@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@)/m.test(output)) {
      format = ' diff-view';
      html = diffRows(output);
    } else if (command.tool === 'working_directory' || command.cmd === 'working_directory') {
      html = '<span class="tool-argument">' + html + '</span>';
    }
  }
  return '<pre class="step-out' + format + '"><code>' + html + '</code></pre>';
}

export function diffRows(diff: string, path = ''): string {
  const rows: string[] = [];
  let language = fileLanguage(path);
  const pending: {mark: string; code: string}[] = [];
  function flush() {
    if (!pending.length) return;
    const before = coloredLines(pending.filter(row => row.mark !== '+').map(row => row.code), language);
    const after = coloredLines(pending.filter(row => row.mark !== '-').map(row => row.code), language);
    let oldLine = 0, newLine = 0;
    for (const {mark} of pending) {
      const html = mark === '-' ? before[oldLine] : after[newLine];
      if (mark !== '+') oldLine++;
      if (mark !== '-') newLine++;
      const type = mark === '+' ? ' diff-add' : mark === '-' ? ' diff-del' : '';
      rows.push('<span class="diff-line' + type + '"><span class="diff-marker">' + mark + '</span>' + html + '</span>');
    }
    pending.length = 0;
  }
  let inHunk = false;
  const lines = diff.replace(/\r\n/g, '\n').split('\n');
  for (const line of lines) {
    if (line.startsWith('diff --git ')) inHunk = false;
    const fileHeader = !inHunk && /^(?:---|\+\+\+)\s/.test(line);
    if (!fileHeader && /^[-+ ]/.test(line)) {
      pending.push({mark: line[0], code: line.slice(1)});
      continue;
    }
    flush();
    if (fileHeader && !path) {
      const filename = line.slice(4).split('\t')[0];
      if (filename !== '/dev/null') language = fileLanguage(filename);
    }
    const hunk = line.startsWith('@@');
    if (hunk) inHunk = true;
    rows.push('<span class="diff-line ' + (hunk ? 'diff-hunk' : 'diff-meta') + '">' + escapeCode(line) + '</span>');
  }
  flush();
  return rows.join('\n');
}
