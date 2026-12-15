-- Akcja po eksporcie: gdy eksportujesz gotowe zdjęcia, program uczy się (w tle) na ich końcowych ustawieniach.
local W = require 'Wspolne'

return {
  postProcessRenderedPhotos = function(functionContext, filterContext)
    local photos = {}
    for sourceRendition, renditionToSatisfy in filterContext:renditions() do
      local ok, pathOrMessage = sourceRendition:waitForRender()
      if ok then
        renditionToSatisfy:renditionIsDone(true, pathOrMessage)
        photos[#photos + 1] = sourceRendition.photo
      else
        renditionToSatisfy:renditionIsDone(false, pathOrMessage)
      end
    end
    if #photos > 0 then W.learnInBackground(photos, 'eksport') end
  end,
}
