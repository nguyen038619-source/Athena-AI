-- Neovim >=0.10: require('codejudge').analyze() or .setup({cli='/absolute/athena-judge'})
local M = { cli = 'athena-judge' }
local ns = vim.api.nvim_create_namespace('codejudge')
local generation = 0
local running = nil
function M.setup(opts) M.cli = opts.cli or M.cli end
function M.cancel()
  generation = generation + 1
  if running then running:kill(15); running = nil end
end
function M.analyze()
  M.cancel()
  local token, buffer = generation, vim.api.nvim_get_current_buf()
  local tick = vim.api.nvim_buf_get_changedtick(buffer)
  local name = vim.api.nvim_buf_get_name(buffer)
  if not name:match('%.py$') and not name:match('%.cpp$') and not name:match('%.cc$') then return end
  if vim.bo[buffer].modified then vim.notify('CodeJudge: save the file before analysis'); return end
  vim.diagnostic.reset(ns, buffer)
  local started, process = pcall(vim.system, {M.cli, 'analyze', name, '--format', 'json'}, { text = true, timeout = 15000 }, function(result)
    vim.schedule(function()
      if token ~= generation or not vim.api.nvim_buf_is_valid(buffer) or tick ~= vim.api.nvim_buf_get_changedtick(buffer) then return end
      running = nil
      if result.code ~= 0 and result.code ~= 1 and result.code ~= 4 then vim.notify('CodeJudge CLI failed or is missing'); return end
      if type(result.stdout) ~= 'string' or #result.stdout > 8 * 1024 * 1024 then vim.notify('CodeJudge report missing or too large'); return end
      local ok, report = pcall(vim.json.decode, result.stdout)
      if not ok or type(report) ~= 'table' or report.schema_version ~= '1.0.0' or type(report.findings) ~= 'table' then
        vim.notify('CodeJudge malformed report or schema mismatch'); return
      end
      local diagnostics = {}
      for _, f in ipairs(report.findings) do
        local r = f.range
        if type(r) ~= 'table' or type(r.start_line) ~= 'number' or type(r.start_column) ~= 'number' or type(r.end_line) ~= 'number' or type(r.end_column) ~= 'number' or type(f.message) ~= 'string' then return end
        -- Core columns are Unicode codepoints; Neovim expects UTF-8 byte columns.
        local first = vim.api.nvim_buf_get_lines(buffer, r.start_line, r.start_line+1, false)[1] or ''
        local last = vim.api.nvim_buf_get_lines(buffer, r.end_line, r.end_line+1, false)[1] or ''
        table.insert(diagnostics, { lnum=r.start_line, col=vim.str_byteindex(first, r.start_column),
          end_lnum=r.end_line, end_col=vim.str_byteindex(last, r.end_column), message=f.message,
          source='CodeJudge', code=f.rule_id, severity=({error=vim.diagnostic.severity.ERROR, warning=vim.diagnostic.severity.WARN, information=vim.diagnostic.severity.INFO})[f.severity] })
      end
      vim.diagnostic.set(ns, buffer, diagnostics)
    end)
  end)
  if started then running = process else vim.notify('CodeJudge executable could not be started') end
end
return M
