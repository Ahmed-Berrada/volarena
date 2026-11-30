-- HTML-only pandoc filter for paper.md.
-- Numbers table captions ("Table 1.") in document order, as the LaTeX build does, moves each
-- caption above its table at page width, and wraps the table in a scrollable container so
-- wide tables scroll on narrow screens. Tables with long text cells are marked `prose-table`
-- so their cells may wrap; numeric tables keep each cell on one line.

local n = 0

local function has_long_cells(tbl)
  for _, body in ipairs(tbl.bodies) do
    for _, row in ipairs(body.body) do
      for _, cell in ipairs(row.cells) do
        if #pandoc.utils.stringify(cell.contents) > 40 then
          return true
        end
      end
    end
  end
  return false
end

function Table(tbl)
  -- Let the browser size columns from their content (pipe tables carry equal fixed widths).
  for i, spec in ipairs(tbl.colspecs) do
    tbl.colspecs[i] = { spec[1], pandoc.ColWidthDefault }
  end
  local out = {}
  local caption = tbl.caption.long
  if #caption > 0 then
    n = n + 1
    local first = caption[1]
    if first.content then
      first.content:insert(1, pandoc.Space())
      first.content:insert(1, pandoc.Strong({ pandoc.Str("Table " .. n .. ".") }))
    end
    table.insert(out, pandoc.Div(caption, pandoc.Attr("", { "table-caption" })))
    tbl.caption = pandoc.Caption()
  end
  local classes = { "table-wrap" }
  if has_long_cells(tbl) then
    table.insert(classes, "prose-table")
  end
  table.insert(out, pandoc.Div({ tbl }, pandoc.Attr("", classes)))
  return out
end
