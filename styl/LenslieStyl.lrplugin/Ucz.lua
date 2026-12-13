local LrTasks = import 'LrTasks'
local LrApplication = import 'LrApplication'
local LrDialogs = import 'LrDialogs'
local LrProgressScope = import 'LrProgressScope'
local LrPathUtils = import 'LrPathUtils'
local W = require 'Wspolne'

LrTasks.startAsyncTask(function()
  local ok, why = W.ready()
  if not ok then LrDialogs.message('Lenslie Styl', why, 'critical') return end
  if W.update() then return end   -- nowa wersja wtyczki pobrana: najpierw restart Lightrooma
  local catalog = LrApplication.activeCatalog()
  local items = W.raws(catalog:getTargetPhotos())
  if #items == 0 then LrDialogs.message('Lenslie Styl', 'Zaznacz obrobione zdjęcia RAW (pliki muszą być na podłączonym dysku).', 'info') return end
  if LrDialogs.confirm('Lenslie Styl',
      'Program nauczy się na ' .. #items .. ' zaznaczonych zdjęciach.\n\nZaznaczaj tylko zdjęcia, które są już obrobione tak, jak chcesz (gotowa sesja).\n\nMoże to potrwać kilka minut (ok. 0,5 s na zdjęcie).', 'Ucz się', 'Anuluj') ~= 'ok' then return end
  local progress = LrProgressScope { title = 'Lenslie Styl – uczę się na Twoich zdjęciach' }
  progress:setCaption('Robię podglądy i uczę się… (' .. #items .. ' zdjęć)')
  local tsv = LrPathUtils.child(W.tmp, 'nauka.tsv')
  local f = io.open(tsv, 'w')
  local n = 0
  for _, it in ipairs(items) do
    local s = it.photo:getDevelopSettings()
    if s.Exposure2012 and s.Temperature then
      f:write(it.path, '\t', LrPathUtils.parent(it.path), '\t', tostring(s.Exposure2012), '\t', tostring(s.Temperature), '\n')
      n = n + 1
    end
  end
  f:close()
  local okRun, txt = W.run('learn ' .. W.q(tsv))
  progress:done()
  LrDialogs.message(okRun and 'Lenslie Styl – nauczone' or 'Lenslie Styl – błąd', txt, okRun and 'info' or 'critical')
end)
