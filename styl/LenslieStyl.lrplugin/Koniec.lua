-- „Skończyłem obróbkę – ucz się”: jedno kliknięcie, bez zaznaczania.
-- Bierze wszystkie obrobione zdjęcia RAW z otwartego folderu/kolekcji i uczy się w tle (pasek aktywności Lightrooma).
local LrTasks = import 'LrTasks'
local LrApplication = import 'LrApplication'
local LrDialogs = import 'LrDialogs'
local W = require 'Wspolne'

LrTasks.startAsyncTask(function()
  local ok, why = W.ready()
  if not ok then LrDialogs.message('Lenslie Styl', why, 'critical') return end
  if W.update() then return end
  local catalog = LrApplication.activeCatalog()
  local photos = W.activePhotos(catalog)
  local raws = W.raws(photos)
  if #raws == 0 then LrDialogs.message('Lenslie Styl', 'Otwórz folder albo kolekcję z obrobioną sesją (pliki RAW na podłączonym dysku).', 'info') return end
  local label = W.sessionName(raws[1].path)
  local list = {}
  for _, it in ipairs(raws) do list[#list + 1] = it.photo end
  pcall(function() LrDialogs.showBezel('Lenslie Styl uczy się na sesji „' .. label .. '” – możesz dalej pracować', 4) end)
  W.learnPhotos(list, label, true)
end)
