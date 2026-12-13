return {
  LrSdkVersion = 10.0,
  LrSdkMinimumVersion = 6.0,
  LrToolkitIdentifier = 'pl.mediawojtczak.lensliestyl',
  LrPluginName = 'Lenslie Styl',
  LrExportMenuItems = {
    { title = 'Lenslie Styl: dopasuj zaznaczone zdjęcia', file = 'Dopasuj.lua' },
    { title = 'Lenslie Styl: ucz się z zaznaczonych zdjęć', file = 'Ucz.lua' },
  },
  LrExportFilterProvider = {
    { title = 'Lenslie Styl: ucz się po eksporcie', file = 'UczPoEksporcie.lua', id = 'lensliestyl_learn' },
  },
  VERSION = { major = 1, minor = 6, revision = 1 },
}
