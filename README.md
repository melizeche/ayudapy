# ayudaPy

Humanitarian platform to help people help people

#### URL

https://ayudapy.org

### DjangoCon US 2022 Talk

https://www.youtube.com/watch?v=vtIxkRnQxvk

### Screenshots

![image](https://github.com/melizeche/ayudapy/assets/484773/6e97d802-016c-4512-b90e-15cf1d7c688d)
![image](https://github.com/melizeche/ayudapy/assets/484773/f2d25a99-8914-454a-897b-7d3e83a4ad5d)


## Requirements

- Python 3.12+
- Django 5.2+
- PostGIS 3.0+
- PostgreSQL 14+
- Gettext 0.19+

## Install

GeoDjango https://kitcharoenp.github.io/gis/2018/06/12/geodjango_installation.html

```
git clone git@github.com:melizeche/ayudapy.git
cd ayudapy
python3 -m venv env
source env/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp conf/.env.example conf/.env # you should edit this file with your configuration
./manage.py migrate
./manage.py compilemessages
./manage.py runserver
```

We use `django-pipeline` to handle CSS/JS assests, and this library requires `yuglify`. To install `yuglify`, issue the following:

```
npm -g install yuglify
```

The above command assumes that [NPM](https://www.npmjs.com/get-npm) is available.

## Install using docker-compose

```
git clone git@github.com:melizeche/ayudapy.git && cd ayudapy
cp conf/.env.example conf/.env # you should edit this file with your configuration
docker-compose up -d --build
docker-compose exec app ./manage.py migrate
```

## Telegram notifications

To get the new help requests in a Telegram group, create a bot with
[@BotFather](https://t.me/BotFather), add it to the group and set these in `conf/.env`:

```
TELEGRAM_BOT_TOKEN=<token from BotFather>
TELEGRAM_CHAT_ID=<id of the group>
```

If either one is missing, nothing is sent.

The requests are not announced one by one: `./manage.py send_telegram_digest`
sends one message with the active requests not announced yet (at most 20 listed,
plus a link to the rest), and nothing if there are none. Schedule it with cron,
for example every half hour:

```
*/30 * * * * cd /path/to/ayudapy && /path/to/venv/bin/python manage.py send_telegram_digest >/dev/null
```

Requests that are no longer active or already resolved when it runs are left out.
If Telegram fails, the command exits with an error (which cron mails, since
only stdout is discarded) and the next run sends those requests.

## Fallen tree reports for municipalities

The `incidents` app lets municipal operators load reports of fallen trees,
wires and poles that reach them by WhatsApp, and coordinate crews on a heat map
at `/denuncias/`. It is private: operators only see their own organization's
reports and get no access to help requests.

To set up a municipality, in the admin (`/jara/`):

1. Create an `Organization` and its *configuración de municipalidad* (city and
   where the map opens).
2. Create each operator's user, add it to the *Operadores de denuncias* group
   (or *Coordinadores de denuncias*), and fill *operador de denuncias* with the
   organization. Mark it as staff only if it should use the admin too.

Operators load reports at `/denuncias/nueva`: they paste the WhatsApp message
and the form picks up the Google Maps location, the phone number and the time.

## Running the tests

The suite needs a PostGIS database, so point `DATABASE_URL` at one (the
`docker-compose` service above works) and run:

```
./manage.py test
```

Useful variations:

```
./manage.py test core.tests.test_api      # a single module
./manage.py test --shuffle                # catch order-dependent tests
./manage.py test --parallel               # faster on multi-core machines
```

The tests never reach the network: `core.tests.helpers.mock_geocoder` replaces
Nominatim, which the models otherwise call on every `save()`.

## Want to help?

* Check/Ask GitHub issues https://github.com/melizeche/ayudapy/issues
* If want you add/modify some string in the core app check the [Internationalization/i18n Guide](I18N-GUIDE.md)
* Any doubts?: Ask in the dev channel @ayudapy_dev in Telegram

## Contributing

1. Fork it!
2. Create your feature branch: `git checkout -b my-new-feature`
3. Commit your changes: `git commit -am 'Add some feature'`
4. Push to the branch: `git push origin my-new-feature`
5. Add your name and git account to the Contributors section in this `README.md` :D
6. Submit a pull request to `dev` branch

## Author

- Marcelo Elizeche Landó https://github.com/melizeche

## Contributors / Thanks

- Agustin Gomez Mansilla https://github.com/gomezag
- Alejandro Duque 🇨🇴 https://github.com/aleducode
- Axel Ferreira https://github.com/axelampro
- Blas Isaias Fernández https://github.com/BlasFerna
- Cabu Vallejos https://github.com/cabupy
- Diego Allen https://github.com/dalleng
- Diego Schulz https://github.com/dschulz
- Diosnel Velázquez https://github.com/diosnelv
- Felipe Hermosilla https://github.com/felipehermosilla
- Félix Pedrozo https://github.com/X1lef
- Grosip https://github.com/grosip
- Guillermo Caballero https://github.com/Guillecaba
- Jean Claude Adams https://github.com/jcroot
- Jesus Alderete https://github.com/jesus-bucksapp
- Joaquín Olivera https://github.com/joaquinolivera
- Jorge Ramírez https://github.com/jorgeramirez
- Juan Hüttemann https://github.com/juanhuttemann
- Leonardo Carreras https://github.com/leocarreras
- Manuel Nuñez https://github.com/manununhez
- Mauricio Medina https://github.com/mauri-medina
- Miguel Báez https://github.com/migueljoba 
- Osbarge https://github.com/osbarge
- Pablo Santa Cruz https://github.com/pablo

## TODO

- Documentation
- Tests
- See Github Issues https://github.com/melizeche/ayudapy/issues

## Apps / Related projects

* iOS app
  * App: https://apps.apple.com/py/app/ayudapy/id1508566089
  * Code: https://github.com/pescode/AyudaPY-iOS
* Android app 
  * App: https://play.google.com/store/apps/details?id=org.ayudapy
  * Code: https://gitlab.com/rubenlop88/ayudapy
* Argentina Por Vos fork 
  * Site : https://argentinaporvos.org/
  * Code: https://github.com/coderio-co/argentinaporvos

## License

This project is licensed under the terms of the GNU Affero General Public License v3.0 - see the [LICENSE](LICENSE) file for details
