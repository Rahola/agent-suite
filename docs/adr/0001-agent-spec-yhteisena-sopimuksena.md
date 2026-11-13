# ADR 0001: Agent Spec on factoryn ja test suiten yhteinen sopimus

Tila: hyväksytty

## Konteksti

Tavoitteena on kaksi järjestelmää: factory, joka tuottaa agentteja, ja test suite, joka testaa niitä. Jos kummallakin on oma käsityksensä siitä, mitä agentti saa tehdä, ne ajautuvat erilleen: factory myöntää oikeuden, jota test suite ei tunne, tai test suite vaatii rajoitetta, jota factory ei osaa rakentaa.

Lisäksi vaatimuksena on alustariippumattomuus. Agentin kuvaus ei saa sisältää minkään pilven, kehyksen tai mallintarjoajan käsitteitä.

## Päätös

Agentti kuvataan yhdellä deklaratiivisella tiedostolla (Agent Spec). Factory lukee sen tuottaakseen ajoympäristön, ja test suite lukee saman tiedoston johtaakseen testit ja hyväksymiskynnykset.

- Totuuden lähde on pydantic-malli. JSON Schema generoidaan siitä.
- Tuntemattomat kentät hylätään.
- Speciin lisätään kenttä vasta, kun jokin valvoo tai testaa sitä.
- Malli ilmaistaan kyvykkyystasona, ei tuotenimenä.

## Seuraukset

Hyvää:

- Testit syntyvät specistä. Uusi työkalumyöntö tuo testinsä mukanaan.
- Löydös voi viitata specin kohtaan, ja korjaussuositus voi olla spec-muutos.
- Specin katselmointi (pull request) on luonteva paikka ihmisen hyväksynnälle.

Huonoa:

- Spec on rikkova rajapinta kahdelle järjestelmälle. Muutokset vaativat versioinnin.
- Kaikkea ei voi ilmaista deklaratiivisesti. Monimutkaiset oikeussäännöt (esim. käyttäjäkohtainen data) vaativat laajennusmekanismin, jota ei ole vielä suunniteltu.

## Harkitut vaihtoehdot

- **Kehyksen oma konfiguraatio** (esim. agenttikehyksen YAML). Hylätty, koska se sitoo kehykseen eikä kata oikeuksia tai kynnyksiä.
- **Erilliset tiedostot factorylle ja test suitelle.** Hylätty yllä kuvatun erilleen ajautumisen takia.
