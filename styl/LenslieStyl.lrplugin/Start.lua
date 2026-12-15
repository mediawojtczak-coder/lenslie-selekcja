-- Uruchamia się razem z Lightroomem: przypomina o nauce na skończonych sesjach (bez okien, krótki komunikat)
local LrTasks = import 'LrTasks'
local LrDialogs = import 'LrDialogs'
local LrPrefs = import 'LrPrefs'

LrTasks.startAsyncTask(function()
  LrTasks.sleep(45)
  local shown = 0
  while _PLUGIN and _PLUGIN.enabled and shown < 3 do
    local prefs = LrPrefs.prefsForPlugin()
    local oldest, name = nil, nil
    for label, t in pairs(prefs.pendingSessions or {}) do
      if type(t) == 'number' and (not oldest or t < oldest) then oldest, name = t, label end
    end
    if oldest and os.time() - oldest > 6 * 3600 and #(prefs.pending or {}) > 0 then
      pcall(LrDialogs.showBezel, 'Lenslie Styl: skończyłeś „' .. name .. '”? Biblioteka → Dodatki modułów zewnętrznych → „Skończyłem obróbkę – ucz się”', 8)
      shown = shown + 1
    end
    LrTasks.sleep(2 * 3600)
  end
end)
