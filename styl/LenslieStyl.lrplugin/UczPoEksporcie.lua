-- Akcja po eksporcie: gdy eksportujesz gotowe zdjęcia, program uczy się (w tle) na ich końcowych ustawieniach.
local LrPathUtils = import 'LrPathUtils'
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
    if W.ready() and #photos > 0 then
      local file = LrPathUtils.child(W.tmp, 'nauka-eksport-' .. os.time() .. '.tsv')
      local n = W.writeLearn(photos, file)
      if n > 0 then W.learnInBackground(file) end
    end
  end,
}
