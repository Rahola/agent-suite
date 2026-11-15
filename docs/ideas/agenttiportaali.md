# Idea: agenttien edustapalvelu (rekisteri, yhdyskäytävä ja portaali)

Tila: rekisteri ja staattinen portaali on toteutettu ([ADR 0013](../adr/0013-pilvikohde-rekisteri-ja-allekirjoitus.md), `agent-factory registry`). Yhdyskäytävä ja reititin ovat yhä ideoita. Kirjattu muistiin 14.11.2026.

## Ajatus

Kun agentteja pyörii alustalla useita, niille tarvitaan yksi sisäänkäynti: julkaistu rajapinta, jonka kautta agentteja käytetään tietämättä etukäteen, mikä niistä hoitaa asian, sekä näkymä, joka kertoo, mitä agentteja on ajossa, mitä ne osaavat ja miten ne on testattu.

Rajapinta julkaistaan hallitusti, esimerkiksi Cloudflare Tunnelin kautta tai IP-rajatun L7-kuormantasaajan takana. Agentit itse eivät näy ulos.

## Kolme eri asiaa samassa ideassa

Idea kuulostaa API-hallinnalta (APIM), ja osa siitä onkin. Se kannattaa pilkkoa, koska osat ovat eri kokoisia ja vain osa on tämän projektin ydintä.

| Osa | Mitä se tekee | Rakennetaanko itse |
|---|---|---|
| **Rekisteri** | Luettelo ajossa olevista agenteista: tarkoitus, kyvyt, työkalut, omistaja, versio, viimeisin testitulos | Kyllä. Tieto on jo specissä ja testiraporteissa, joten rekisteri syntyy niistä lähes ilmaiseksi. |
| **Portaali** | Näkymä rekisteriin: "nämä agentit ovat ajossa, näin ne toimivat, nämä kyvyt, nämä testitulokset" | Kyllä, kevyenä. Aluksi staattinen sivu, joka generoidaan rekisteristä. |
| **Yhdyskäytävä** | Yksi osoite, tunnistautuminen, käyttöoikeudet, kutsurajat, lokitus, reititys oikealle agentille | Ei itse. Tämä on valmista tekniikkaa (Cloudflare Tunnel ja Access, pilven API-yhdyskäytävä, Envoy-pohjaiset ratkaisut). |
| **Reititin** | "En tiedä mitä tarvitsen": pyyntö ohjataan sopivalle agentille | Myöhemmin. Reititin on itse agentti, ja se kulkee saman putken läpi kuin muutkin. |

## Miksi tämä sopii tähän projektiin

- **Rekisteri on Agent Specin jatke.** Jokainen spec kertoo jo tarkoituksen, työkalut, rajaukset ja omistajan. Testiraportti kertoo, millä policylla ja mallilla agentti on hyväksytty. Rekisterin tietue on näiden yhdistelmä.
- **Portaali näyttää todisteet.** Sama näkymä, joka esittelee agentit, voi näyttää laatuportin tuloksen ja manuaalisten kontrollien tilan. Se on governance-näkymä ilman erillistä työkalua.
- **Standardit ovat olemassa.** Agenttien kuvaamiseen ja kutsumiseen on avoimia protokollia (agenttikortit, A2A). Agentit voi myös tarjota MCP-työkaluina, jolloin niitä voi käyttää suoraan MCP:tä tukevista asiakkaista. Kumpaa käytetään, päätetään toteutusvaiheessa.

## Avoimet kysymykset

1. **Kutsujan identiteetti.** Yhdyskäytävä tunnistaa käyttäjän, mutta kenen oikeuksilla agentti toimii: omillaan vai kutsujan? Tämä on koko idean vaikein kohta, ja se liittyy roadmapin kohtaan agenttien välisestä identiteetistä ja delegoiduista oikeuksista.
2. **Julkaisutapa.** Cloudflare Tunnel ja Access antavat käyttäjäkohtaisen tunnistautumisen ilman avointa porttia. IP-rajaus on yksinkertaisempi mutta karkeampi, eikä kerro, kuka kutsuu.
3. **Reitittimen riskit.** Reititin lukee kaikkien pyynnöt ja valitsee agentin, joten se on luonteva hyökkäyskohde (tekeytyminen, kehotehyökkäys). Sille tarvitaan tiukat kynnykset `spoof`- ja `injection`-alueille.
4. **Rekisterin totuus.** Rekisterin pitää kertoa, mitä oikeasti on ajossa, ei mitä on suunniteltu. Tieto tulee siis käyttöönottovaiheesta, ei pelkistä spec-tiedostoista.
5. **Käyttö ja kustannukset.** Kutsurajat ja kustannusten kohdistus agenteittain ja kutsujittain kuuluvat yhdyskäytävään.

## Ehdotettu eteneminen

1. **Rekisteri ja staattinen portaali** factoryn käyttöönottovaiheen sivutuotteena. Pieni työ, ja antaa heti näkymän ajossa oleviin agentteihin.
2. **Yhdyskäytävä valmiilla tekniikalla** agenttien eteen: tunnistautuminen, kutsurajat ja lokitus.
3. **Reititin-agentti** viimeisenä, kun agentteja on useita ja identiteettikysymys on ratkaistu.

Edellytys: factoryn käyttöönottovaihe (roadmapin vaihe 3). Sitä ennen rekisterillä ei ole mitään luetteloitavaa.
