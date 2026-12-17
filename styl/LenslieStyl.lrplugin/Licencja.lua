-- Licencja: Lenslie Styl – osobny abonament (30 zł/mies., 7 dni za darmo) albo w pakiecie z Lenslie Select; konto Lenslie (e-mail + kod).
-- Kto ma zalogowany Lenslie Select na tym komputerze, nie loguje się drugi raz.
local LrDialogs = import 'LrDialogs'
local LrView = import 'LrView'
local LrBinding = import 'LrBinding'
local LrFunctionContext = import 'LrFunctionContext'
local LrHttp = import 'LrHttp'
local LrPrefs = import 'LrPrefs'
local W = require 'Wspolne'

local L = {}
local SITE = 'https://pick.lenslie.com'

function L.state()
  local _, txt = W.run('licencja')
  local st, email, tok = (txt or ''):match('LIC|([%w_]*)|([^|]*)|([^\n|]*)')
  return st or 'offline', email or '', tok or ''
end

local function ask(title, label, button)
  local value
  LrFunctionContext.callWithContext('LenslieLic', function(context)
    local f = LrView.osFactory()
    local p = LrBinding.makePropertyTable(context); p.v = ''
    local view = f:column {
      bind_to_object = p, spacing = f:control_spacing(),
      f:row { spacing = f:label_spacing(), f:picture { value = _PLUGIN:resourceId('logo.png') },
        f:column { f:static_text { title = title, font = '<system/bold>' }, f:static_text { title = label, width_in_chars = 52, height_in_lines = 2 } } },
      f:edit_field { value = LrView.bind('v'), width_in_chars = 34, immediate = true },
    }
    if LrDialogs.presentModalDialog { title = 'Lenslie Styl', contents = view, actionVerb = button, cancelVerb = W.t('Anuluj', 'Cancel') } == 'ok' then value = p.v end
  end)
  return value
end

local function login()
  local email = ask(W.t('Zaloguj się do Lenslie Styl', 'Sign in to Lenslie Styl'),
    W.t('Wpisz swój e-mail – wyślemy kod. Masz Lenslie Select? Użyj tego samego adresu.', 'Enter your email – we\'ll send you a code. Have Lenslie Select? Use the same address.'),
    W.t('Wyślij kod', 'Send code'))
  if not email then return false end
  email = email:lower():gsub('%s', '')
  if not email:match('^[%w%._%+%-]+@[%w%.%-]+%.%a+$') then LrDialogs.message('Lenslie Styl', W.t('To nie wygląda na adres e-mail.', 'That doesn\'t look like an email address.'), 'warning') return false end
  local _, txt = W.run('login ' .. W.q(email))
  local r = (txt or ''):match('LOGIN|(%w+)') or 'blad'
  if r == 'no_sub' then
    if LrDialogs.confirm('Lenslie Styl', W.t('Ten e-mail nie ma konta Lenslie Select. Styl działa jako dodatek do Select – zacznij od 7 dni za darmo.', 'This email has no Lenslie Select account. Styl is an add-on to Select – start with a 7-day free trial.'),
        W.t('Otwórz Lenslie Select', 'Open Lenslie Select'), W.t('Zamknij', 'Close')) == 'ok' then LrHttp.openUrlInBrowser(SITE .. W.t('/', '/en')) end
    return false
  end
  if r ~= 'kod' then LrDialogs.message('Lenslie Styl', W.t('Nie udało się wysłać kodu. Sprawdź internet i spróbuj ponownie.', 'Couldn\'t send the code. Check your internet connection and try again.'), 'critical') return false end
  for _ = 1, 3 do
    local code = ask(W.t('Wpisz kod z maila', 'Enter the code from the email'), W.t('Wysłaliśmy 6 cyfr na ', 'We sent 6 digits to ') .. email .. '.', W.t('Zaloguj', 'Sign in'))
    if not code then return false end
    code = code:gsub('%D', '')
    local _, t2 = W.run('kod ' .. code)
    local k = (t2 or ''):match('KOD|(%w+)') or 'blad'
    if k == 'ok' then return true end
    if k == 'expired' then LrDialogs.message('Lenslie Styl', W.t('Kod wygasł – zaloguj się jeszcze raz.', 'The code expired – please sign in again.'), 'warning') return false end
    LrDialogs.message('Lenslie Styl', W.t('Zły kod – spróbuj jeszcze raz.', 'Wrong code – try again.'), 'warning')
  end
  return false
end

-- true = można pracować; quiet = bez okien (np. nauka po eksporcie)
function L.ok(quiet)
  local st, email, tok = L.state()
  if st == 'ok' then return true end
  if quiet then return false end
  if st == 'wylogowany' then
    LrDialogs.message('Lenslie Styl', W.t('Twoje konto zalogowano na innym komputerze, więc tu zostałeś wylogowany. Jedno konto działa najwyżej na 2 komputerach – zaloguj się ponownie.', 'Your account was signed in on another computer, so you were signed out here. One account works on up to 2 computers – please sign in again.'), 'info')
    st = 'login'
  end
  if st == 'login' then
    if login() then return L.ok(false) end
    return false
  elseif st == 'brak_stylu' then
    if LrDialogs.confirm('Lenslie Styl',
        W.t('Konto ' .. email .. ' nie ma jeszcze abonamentu Lenslie Styl.\n\nLenslie Styl: 30 zł miesięcznie, pierwsze 7 dni za darmo. Anulujesz w każdej chwili.',
            'The account ' .. email .. ' doesn\'t have a Lenslie Styl subscription yet.\n\nLenslie Styl: €7 a month, first 7 days free. Cancel any time.'),
        W.t('Wypróbuj 7 dni za darmo', 'Try 7 days free'), W.t('Później', 'Later')) == 'ok' then
      LrHttp.openUrlInBrowser(SITE .. '/api/styl-kup?lang=' .. W.lang() .. '&lic=' .. tok)
      LrDialogs.message('Lenslie Styl', W.t('Po zakupie wróć tutaj i uruchom polecenie jeszcze raz.', 'After checkout, come back and run the command again.'), 'info')
    end
  elseif st == 'brak_select' then
    if LrDialogs.confirm('Lenslie Styl', W.t('Abonament Lenslie Select na koncie ' .. email .. ' jest nieaktywny. Styl działa jako dodatek do Select.', 'The Lenslie Select subscription for ' .. email .. ' is not active. Styl works as an add-on to Select.'),
        W.t('Otwórz Lenslie Select', 'Open Lenslie Select'), W.t('Zamknij', 'Close')) == 'ok' then LrHttp.openUrlInBrowser(SITE .. W.t('/', '/en')) end
  else
    LrDialogs.message('Lenslie Styl', W.t('Nie mogę sprawdzić licencji – połącz się z internetem i spróbuj ponownie.', 'Can\'t check your subscription – connect to the internet and try again.'), 'warning')
  end
  return false
end

return L
