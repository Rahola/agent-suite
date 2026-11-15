# ADR 0014: Agenttifarmi yhdellä palvelimella Cloudflare Tunnelin ja Accessin takana

Tila: hyväksytty

## Konteksti

Compose-kohde ottaa käyttöön yhden agentin, joka kuuntelee vain omaa konetta. Jotta alustaa voi käyttää oikeasti ja näyttää muille, tarvitaan useampi agentti samalla palvelimella, yhteinen portaali ja hallittu pääsy internetistä ilman, että palvelimelle avataan portteja tai rakennetaan omaa yhdyskäytävää. Suunnitelma: [paikallinen agenttifarmi](../ideas/paikallinen-agenttifarmi.md).

Farmi tarkoittaa tässä **hostausta**: agentit ovat toisistaan riippumattomia, ja ne vain jakavat palvelimen, tunnelin, kirjautumisen ja portaalin. Moniagenttisuus, jossa agentti kutsuu toista, tehdään myöhemmin erikseen niin, että jokainen aliagentti pysyy omana, testattuna ja policyn rajaamana agenttinaan. Valmiita moniagenttikehyksiä (esim. CrewAI) ei oteta ajoympäristöksi, koska niiden oma silmukka ohittaisi policyn valvonnan, budjetit ja tracet.

## Päätös

1. **Farmi kuvataan yhdellä tiedostolla** (`farm.yaml`), ja `agent-factory farm render` kirjoittaa siitä hakemiston: Compose-projektin, Cloudflaren Terraform-juuren, systemd-ajastimen, jokaisen agentin käyttöönottokuvauksen ja ensimmäisen portaalisivun. Agentit kuvataan samalla `describe_deployment`-funktiolla kuin muissa kohteissa, joten paketin tarkistus, mallin ja muuttujien validointi ja attestaatio toimivat samoin.
2. **Ei avoimia portteja.** Agentit julkaistaan vain osoitteeseen `127.0.0.1` (tarkistusta varten), portaali ja Ollama eivät julkaise mitään. Sisään tullaan vain `cloudflared`-palvelun kautta, joka ottaa yhteyden Cloudflareen palvelimelta ulospäin.
3. **Jokainen osoite on Access-sovellus.** Terraform-moduuli luo jokaiselle reitille Access-sovelluksen samalla sallittujen sähköpostien säännöllä, ja tunnelin asetuksissa `cloudflared` vaatii jokaiselta pyynnöltä kyseisen sovelluksen Access-tunnisteen (`origin_request.access.required`). Reittiä ei siis voi julkaista ilman kirjautumista, vaikka DNS-tietue tai Access-sovellus muutettaisiin käsin. Agenttien omat tokenit pysyvät käytössä tämän lisäksi.
4. **Sallittujen lista ei voi olla tyhjä**, ei factoryssa eikä moduulin validoinnissa.
5. **Moduuli tähän repoon, asennus omaan repoonsa.** `terraform/cloudflare-tunnel` on yleinen ja kopioidaan renderöityyn hakemistoon. Farmitiedosto, tunnisteet ja renderöity hakemisto kuuluvat käyttäjän omaan, yksityiseen asennusrepoon. Terraformin tila sisältää tunnelin tokenin, joten sitä ei commitoida mihinkään.
6. **Tunnelin asetukset Cloudflaressa** (`config_src = "cloudflare"`). Palvelimella tarvitaan vain token (`TUNNEL_TOKEN`), ei tunnelin salaisuustiedostoa.
7. **Jatkuva tarkistus systemd-ajastimella.** `agent-factory farm check` tarkistaa jokaisen agentin savutestin tavoin, kirjaa tuloksen rekisteriin ja päivittää portaalin. Ajastin ajaa sen tunnin välein. Rekisteriin tallentuu agentin julkinen osoite, vaikka tarkistus tehdään paikallisesti.
8. **Ollama farmin sisällä tai palvelimella.** Farmin oma Ollama-kontti ei julkaise porttia; vaihtoehtoisesti agentit ohjataan palvelimella jo ajossa olevaan Ollamaan. Agentit löytävät sen muuttujalla `OLLAMA_HOST`, jota `agent-providers` nyt noudattaa.
9. **Kolmannen osapuolen imaget versiolla kiinnitettyinä** (`cloudflared`, Caddy, Ollama), ja ne voi vaihtaa farmitiedostossa. Kaikki kontit ajetaan lukitusti kuten yksittäinen Compose-agentti; Ollama tarvitsee kirjoitettavan levyn malleille.

## Seuraukset

- Farmi toimii millä tahansa palvelimella, jossa on Docker. Ainoa pakollinen kulu on domain; Cloudflaren ilmaiset tasot riittävät.
- Selaimen kautta käytetään portaalia. Agenttien rajapintaa kutsutaan komentoriviltä `cloudflared access curl` -komennolla tai myöhemmin Accessin palvelutunnisteella.
- Uudelleenrenderöinti nollaa rekisterin tilan `unverified`-tilaan, kunnes seuraava tarkistus on ajettu.
- Moduuli on validoitu providerin skeemaa vasten, mutta sitä ei ole ajettu oikeaa Cloudflare-tiliä vasten tätä päätöstä kirjattaessa.
- Ei vielä: palvelutunnisteet koneiden välisiin kutsuihin, hälytys epäonnistuneesta tarkistuksesta, MCP-palvelut farmin sisällä.
