-- Pole „Lenslie Styl” w panelu Metadane: czy zdjęcie zostało dopasowane / nauczone
return {
  metadataFieldsForPhotos = {
    { id = 'stan', title = 'Lenslie Styl', dataType = 'string', readOnly = true, searchable = true, browsable = true },
    { id = 'zmiana', title = 'Adjustment', dataType = 'string', readOnly = true },
  },
  schemaVersion = 1,
}
