-- Minimal Neovim config for desktop-mcp tests. Load it with `nvim -u` so no
-- personal config is involved. `:Files` opens a floating file picker: typing
-- filters it, Enter opens the first match, Escape closes it. Each step is
-- appended as JSON to the file in g:fixture_events, the test's ground truth.

vim.o.termguicolors = true
vim.o.swapfile = false
vim.o.shada = ""

local function event(kind, data)
  local path = vim.g.fixture_events
  if path then
    vim.fn.writefile({ vim.json.encode(vim.tbl_extend("force", { kind = kind }, data or {})) }, path, "a")
  end
end

local function files()
  local names = vim.fn.readdir(vim.fn.getcwd())
  table.sort(names)
  return names
end

vim.api.nvim_create_user_command("Files", function()
  local all = files()
  local buf = vim.api.nvim_create_buf(false, true)
  local width, height = 48, math.min(#all + 1, 16)
  local win = vim.api.nvim_open_win(buf, true, {
    relative = "editor", style = "minimal", border = "rounded", title = " Files ", title_pos = "center",
    width = width, height = height,
    row = math.floor((vim.o.lines - height) / 2), col = math.floor((vim.o.columns - width) / 2),
  })
  local matches = all
  local function render(query)
    matches = vim.tbl_filter(function(name) return name:find(query, 1, true) ~= nil end, all)
    vim.api.nvim_buf_set_lines(buf, 1, -1, false, matches)
  end
  vim.api.nvim_buf_set_lines(buf, 0, -1, false, { "> " })
  render("")
  event("picker_opened", { files = all })

  vim.api.nvim_create_autocmd("TextChangedI", { buffer = buf, callback = function()
    local query = (vim.api.nvim_buf_get_lines(buf, 0, 1, false)[1] or ""):gsub("^> ?", "")
    render(query)
    event("filtered", { query = query, matches = matches })
  end })
  local function close()
    vim.cmd.stopinsert()
    if vim.api.nvim_win_is_valid(win) then vim.api.nvim_win_close(win, true) end
  end
  vim.keymap.set("i", "<CR>", function()
    local choice = matches[1]
    close()
    if choice then
      vim.cmd.edit(vim.fn.fnameescape(choice))
      event("opened", { file = choice })
    end
  end, { buffer = buf })
  vim.keymap.set({ "i", "n" }, "<Esc>", function() close(); event("closed") end, { buffer = buf })
  vim.cmd.startinsert({ bang = true })
end, {})

event("started")
