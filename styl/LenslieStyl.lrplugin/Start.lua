-- Uruchamia się razem z Lightroomem: przypomina o nauce na skończonych sesjach (bez okien, krótki komunikat)
local LrTasks = import 'LrTasks'
local LrDialogs = import 'LrDialogs'
local LrPrefs = import 'LrPrefs'

-- instrukcja nauki po eksporcie: pokazuje się, dopóki eksport z nauką nie zadziała pierwszy raz
LrTasks.startAsyncTask(function()
  LrTasks.sleep(20)
  local prefs = LrPrefs.prefsForPlugin()
  if _PLUGIN.enabled and not prefs.exportOn and os.time() >= (prefs.exportHelpAt or 0) then
    require('Eksport').show()
  end
end)

LrTasks.startAsyncTask(function()
  LrTasks.sleep(45)
  local shown = 0
  while _PLUGIN and _PLUGIN.enabled and shown < 3 do
    local prefs = LrPrefs.prefsForPlugin()
    local oldest, name = nil, nil
    for label, t in pairs(prefs.pendingSessions or {}) do
      if type(t) == 'number' and (not oldest or t < oldest) then oldest, name = t, label end
    end
    if not prefs.exportOn and oldest and os.time() - oldest > 6 * 3600 and #(prefs.pending or {}) > 0 then
      pcall(LrDialogs.showBezel, 'Lenslie Styl: skończyłeś „' .. name .. '”? Biblioteka → Dodatki modułów zewnętrznych → „Skończyłem obróbkę – ucz się”', 8)
      shown = shown + 1
    end
    LrTasks.sleep(2 * 3600)
  end
end)
