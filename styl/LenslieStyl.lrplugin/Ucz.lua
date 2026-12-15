-- Nauka z zaznaczonych zdjęć (gdy chcesz wybrać tylko część sesji)
local LrTasks = import 'LrTasks'
local LrApplication = import 'LrApplication'
local LrDialogs = import 'LrDialogs'
local W = require 'Wspolne'

LrTasks.startAsyncTask(function()
  local ok, why = W.ready()
  if not ok then LrDialogs.message('Lenslie Styl', why, 'critical') return end
  if W.update() then return end
  if not require('Licencja').ok() then return end
  local catalog = LrApplication.activeCatalog()
  local items = W.raws(catalog:getTargetPhotos())
  if #items == 0 then LrDialogs.message('Lenslie Styl', W.t('Zaznacz obrobione zdjęcia RAW (pliki muszą być na podłączonym dysku).', 'Select edited RAW photos (the files must be on a connected drive).'), 'info') return end
  local list = {}
  for _, it in ipairs(items) do list[#list + 1] = it.photo end
  W.learnPhotos(list, W.sessionName(items[1].path), true)
end)
