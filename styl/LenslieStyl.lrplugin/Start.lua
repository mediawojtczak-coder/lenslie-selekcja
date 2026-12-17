local W = require 'Wspolne'
-- Uruchamia się razem z Lightroomem: przypomina o nauce na skończonych sesjach (bez okien, krótki komunikat)
local LrTasks = import 'LrTasks'
local LrDialogs = import 'LrDialogs'
local LrPrefs = import 'LrPrefs'

-- instrukcja nauki po eksporcie: pokazuje się, dopóki eksport z nauką nie zadziała pierwszy raz
LrTasks.startAsyncTask(function()
  LrTasks.sleep(20)
  local prefs = LrPrefs.prefsForPlugin()
  local Kr = require 'Kreator'
  if Kr.needed() or not prefs.langGuess then require('Wspolne').ready() end
  if _PLUGIN.enabled and Kr.needed() and os.time() - (prefs.kreatorAt or 0) > 3 * 24 * 3600 then
    Kr.run()            -- nowy użytkownik: najpierw pierwsza nauka
  elseif _PLUGIN.enabled and not prefs.exportOn and os.time() >= (prefs.exportHelpAt or 0) then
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
      pcall(LrDialogs.showBezel, W.t('Lenslie Styl: skończyłeś „', 'Lenslie Styl: done with “') .. name .. W.t('”? Library → Plug-in Extras → „Lenslie Styl: Done Editing – Learn”', '”? Library → Plug-in Extras → “Lenslie Styl: Done Editing – Learn”'), 8)
      shown = shown + 1
    end
    LrTasks.sleep(2 * 3600)
  end
end)

-- aktualizacja w tle ok. minuty po starcie Lightrooma (także dla tych, którzy tylko eksportują z nauką)
LrTasks.startAsyncTask(function()
  LrTasks.sleep(60)
  if _PLUGIN and _PLUGIN.enabled then LrTasks.pcall(W.updateQuiet) end
end)
