import React from 'react'

interface MarkdownMessageProps {
  content: string
}

const INLINE_TOKEN_REGEX = /(\*\*[^\n]+?\*\*|`[^`\n]+?`|\*[^*\n]+?\*)/g
const BULLET_LINE_REGEX = /^\s*[-*•]\s+(.+)$/
const NUMBERED_LINE_REGEX = /^\s*\d+[.)]\s+(.+)$/
const HEADING_LINE_REGEX = /^\s*(#{1,3})\s+(.+)$/
const TABLE_DIVIDER_REGEX = /^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$/

function renderInlineMarkdown(text: string, keyPrefix: string): React.ReactNode[] {
  const parts = text.split(INLINE_TOKEN_REGEX)
  return parts
    .filter((part) => part.length > 0)
    .map((part, idx) => {
      const key = `${keyPrefix}-${idx}`
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
        return (
          <strong key={key} className="font-semibold text-[#202A33]">
            {part.slice(2, -2)}
          </strong>
        )
      }
      if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
        return (
          <em key={key} className="italic text-[#202A33]">
            {part.slice(1, -1)}
          </em>
        )
      }
      if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
        return (
          <code
            key={key}
            className="rounded border border-[#DEDCD5] bg-[#F8F7F4] px-1.5 py-0.5 font-mono text-[0.85em] text-[#202A33]"
          >
            {part.slice(1, -1)}
          </code>
        )
      }
      return <React.Fragment key={key}>{part}</React.Fragment>
    })
}

function parseTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim())
}

export const MarkdownMessage: React.FC<MarkdownMessageProps> = ({ content }) => {
  const lines = content.replace(/\r\n/g, '\n').split('\n')
  const blocks: React.ReactNode[] = []

  let i = 0
  let blockIdx = 0

  while (i < lines.length) {
    const line = lines[i]

    if (!line.trim()) {
      i += 1
      continue
    }

    // Fenced code blocks ```lang ... ```
    if (line.trim().startsWith('```')) {
      const lang = line.trim().slice(3).trim()
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i])
        i += 1
      }
      if (i < lines.length && lines[i].trim().startsWith('```')) {
        i += 1
      }
      const key = `code-${blockIdx++}`
      blocks.push(
        <div key={key} className="overflow-x-auto rounded-md border border-[#DEDCD5] bg-[#202A33] p-3 text-xs text-[#F8F7F4]">
          {lang && (
            <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#EF8557]">
              {lang}
            </p>
          )}
          <pre className="whitespace-pre font-mono leading-relaxed">{codeLines.join('\n')}</pre>
        </div>,
      )
      continue
    }

    // Pipe Markdown tables
    if (
      line.includes('|') &&
      i + 1 < lines.length &&
      TABLE_DIVIDER_REGEX.test(lines[i + 1])
    ) {
      const headers = parseTableRow(line)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].includes('|') && lines[i].trim() !== '') {
        rows.push(parseTableRow(lines[i]))
        i += 1
      }
      const key = `tbl-${blockIdx++}`
      blocks.push(
        <div key={key} className="overflow-x-auto rounded-md border border-[#DEDCD5] bg-white">
          <table className="min-w-full divide-y divide-[#DEDCD5] text-xs">
            <thead className="bg-[#F8F7F4]">
              <tr>
                {headers.map((h, hIdx) => (
                  <th key={hIdx} className="px-3 py-2 text-left font-semibold text-[#202A33]">
                    {renderInlineMarkdown(h, `${key}-h-${hIdx}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DEDCD5]">
              {rows.map((row, rIdx) => (
                <tr key={rIdx} className="hover:bg-[#F8F7F4]/60">
                  {row.map((cell, cIdx) => (
                    <td key={cIdx} className="px-3 py-2 text-[#202A33]">
                      {renderInlineMarkdown(cell, `${key}-r-${rIdx}-c-${cIdx}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      continue
    }

    // Headings
    const headingMatch = line.match(HEADING_LINE_REGEX)
    if (headingMatch) {
      const level = headingMatch[1].length
      const key = `h-${blockIdx++}`
      blocks.push(
        <p
          key={key}
          className={`font-semibold text-[#202A33] ${
            level === 1 ? 'text-base' : 'text-sm'
          }`}
        >
          {renderInlineMarkdown(headingMatch[2].trim(), key)}
        </p>,
      )
      i += 1
      continue
    }

    // Bullet lists
    if (BULLET_LINE_REGEX.test(line)) {
      const items: string[] = []
      while (i < lines.length) {
        const match = lines[i].match(BULLET_LINE_REGEX)
        if (!match) break
        items.push(match[1].trim())
        i += 1
      }
      const listKey = `ul-${blockIdx++}`
      blocks.push(
        <ul key={listKey} className="list-disc space-y-1.5 pl-5 text-[#202A33]">
          {items.map((itemText, itemIdx) => (
            <li key={`${listKey}-${itemIdx}`} className="leading-relaxed">
              {renderInlineMarkdown(itemText, `${listKey}-${itemIdx}`)}
            </li>
          ))}
        </ul>,
      )
      continue
    }

    // Numbered lists
    if (NUMBERED_LINE_REGEX.test(line)) {
      const items: string[] = []
      while (i < lines.length) {
        const match = lines[i].match(NUMBERED_LINE_REGEX)
        if (!match) break
        items.push(match[1].trim())
        i += 1
      }
      const listKey = `ol-${blockIdx++}`
      blocks.push(
        <ol key={listKey} className="list-decimal space-y-1.5 pl-5 text-[#202A33]">
          {items.map((itemText, itemIdx) => (
            <li key={`${listKey}-${itemIdx}`} className="leading-relaxed">
              {renderInlineMarkdown(itemText, `${listKey}-${itemIdx}`)}
            </li>
          ))}
        </ol>,
      )
      continue
    }

    // Paragraphs
    const paragraphLines: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !lines[i].trim().startsWith('```') &&
      !HEADING_LINE_REGEX.test(lines[i]) &&
      !BULLET_LINE_REGEX.test(lines[i]) &&
      !NUMBERED_LINE_REGEX.test(lines[i]) &&
      !(lines[i].includes('|') && i + 1 < lines.length && TABLE_DIVIDER_REGEX.test(lines[i + 1]))
    ) {
      paragraphLines.push(lines[i])
      i += 1
    }

    const pKey = `p-${blockIdx++}`
    blocks.push(
      <p key={pKey} className="leading-relaxed text-[#202A33]">
        {paragraphLines.map((pLine, lineIdx) => (
          <React.Fragment key={`${pKey}-l-${lineIdx}`}>
            {lineIdx > 0 && <br />}
            {renderInlineMarkdown(pLine, `${pKey}-l-${lineIdx}`)}
          </React.Fragment>
        ))}
      </p>,
    )
  }

  return <div className="space-y-2.5 text-sm leading-relaxed">{blocks}</div>
}
