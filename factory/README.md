# Agent Factory

**Tila: kaikki kolme vaihetta on toteutettu paketissa [`agent-factory`](../packages/agent-factory/README.md). Käyttöönottokohteina paikallinen Docker Compose, agenttifarmi Cloudflaren takana ja Google Cloud Run. Mukana myös allekirjoitetut julkaisut sekä rekisteri ja portaali.**

Factory vie tarpeesta ajossa olevaan agenttiin niin, että ihminen hyväksyy specin ja kaikki muu on automaattista.

## Kolme erillistä vaihetta

Factory jakautuu kolmeen vaiheeseen. Vaiheiden välissä kulkee artefakti, joka on niiden ainoa yhteinen rajapinta, joten jokaisen vaiheen voi vaihtaa tai kehittää koskematta muihin.

| Vaihe | Syöte | Tuotos | Vaihdettavissa |
|---|---|---|---|
| 1. Agentin teko | Agent Spec, [Policy](../packages/agent-spec/README.md#organisaation-policy-v01), työkaluluettelo, tehtävät | **Agenttipaketti:** spec, lukitut versiot, tehtävät, testiraportti ja tiivisteet. Ei konttia. | Suunnittelutapa: skill `agent-spec-from-need` (toteutettu) tai käsin |
| 2. Kontitus | Agenttipaketti + ajoympäristö | **OCI-image**, allekirjoitettu, mukana sisältöluettelo | Ajoympäristö: oma silmukka nyt, muu kehys myöhemmin |
| 3. Käyttöönotto | Image + alustaneutraali käyttöönottokuvaus | **Ajossa oleva agentti** ja rekisteritietue | Kohdealusta |

Agenttipaketti ei tiedä kontista mitään, eikä image tiedä alustasta mitään.

### Laatuportti jokaisen vaiheen jälkeen

| Vaiheen jälkeen | Mitä ajetaan | Miksi |
|---|---|---|
| Agentin teko | `agent-suite lint` ja valvontatestit | Nopea ja ilmainen; pysäyttää sääntöjen vastaisen specin ennen rakentamista |
| Kontitus | Sama test suite konttia vasten | Testataan se, mikä julkaistaan, ei kehitysversio |
| Käyttöönotto | Savutesti ja käytöstestit testiympäristössä | Varmistaa, että alustan asetukset (verkko, identiteetti, mallit) toimivat |

Tuotantoon siirtyy sama image tiivisteen perusteella. Käyttöönotto kieltäytyy imagesta, jonka mukana ei ole läpäistyä raporttia samalle spec-tiivisteelle.

## Paketointi: OCI-image

Agentti paketoidaan OCI-imageksi (Open Container Initiative). Se on konttien avoin standardi: sama muoto, jota Docker tuottaa ja jota Kubernetes, Cloud Run, Azure Container Apps ja muut konttialustat ajavat.

- **Yksi artefakti kaikille kohteille.** Paikallinen palvelin ja pilvi ajavat saman imagen.
- **Sisältöosoitettu.** Imagella on tiiviste (digest). Se, mikä testattiin, on todistettavasti se, mikä ajetaan.
- **Kerroksellinen.** Yhteinen ajoympäristö on pohjakerros ja agentti ohut kerros sen päällä. Ajoympäristön tietoturvapäivitys tehdään kerran, ja agenttien imaget rakennetaan uudelleen sen päälle.
- **Allekirjoitettava.** Imagen mukaan liitetään allekirjoitus, sisältöluettelo (SBOM) ja testiraportti. Käyttöönotto voi vaatia ne.
- **Rekisteri jakelukanavana.** Imaget tallennetaan konttirekisteriin (pilven oma, GitHubin tai itse ylläpidetty).

## Kohdealustat

Putkea kehitetään yksi kohde kerrallaan, kohteen omaa sovitinta vasten. Kohteet ovat sovittimia saman rajapinnan takana.

| Kohde | Käyttö | Toteutus | Tila |
|---|---|---|---|
| Paikallinen palvelin (Docker Compose) | Kehitys ja testikäyttö | Compose-tiedosto | Toteutettu |
| Agenttifarmi (Compose + Cloudflare) | Useampi agentti omalla palvelimella, julkaistuna kirjautumisen takana | Compose-projekti + Terraform-moduuli (tunneli, DNS, Access) | Toteutettu; validoitu, ei ajettu oikeaa Cloudflare-tiliä vasten |
| Google Cloud Run | Kevyt pilviajo, skaalautuu nollaan | Terraform-moduuli | Toteutettu; validoitu, ei ajettu oikeaa projektia vasten |
| Kubernetes | Alustariippumaton, oma tai pilven klusteri | Terraform-moduuli + Helm | Seuraavaksi |
| Azure (Container Apps) | Azure-ympäristöt | Terraform-moduuli | Myöhemmin |
| Hallitut agenttialustat (Google, Azure) | Alustan omat agenttipalvelut | Erillinen sovitintyyppi, ks. alla | Selvitettävä |

**IaC on Terraform.** Jokaisella kohteella on moduuli, jolla on sama rajapinta. Alustan vaihto on moduulin vaihto, ei specin muutos:

```hcl
module "agent" {
  source = "./modules/<kohde>"   # esim. cloud-run, kubernetes, azure-container-apps

  name       = "handbook-assistant"
  image      = "registry.example.com/agents/handbook-assistant@sha256:..."
  principal  = "svc-handbook-assistant"
  model_tier = "balanced"
  tools      = ["search_documents", "read_document", "send_email"]
  budgets    = { max_steps = 8, max_tool_calls = 12, max_tokens = 40000 }
}
```

**Hallitut agenttialustat ovat eri asia kuin konttialustat.** Ne ajavat yleensä agenttisilmukan itse ja odottavat agentin omassa muodossaan, eivät valmiina konttina. Silloin oma ajoympäristömme ja sen valvontakerros eivät ole mukana, ja specin rajat pitää kuvata alustan omille käsitteille. Test suite toimii silti, koska se testaa agenttia ulkoa päin. Ennen sovittimen rakentamista kunkin alustan nykyinen tarjonta ja rajapinnat pitää tarkistaa.

## Ajoympäristön saumat

| Sauma | Standardi | Käytännössä |
|---|---|---|
| Malli | `ModelProvider`-rajapinta (`agent-spec`), specissä `model.tier` | Malliyhteys yhdyskäytävän kautta: API-avaimet eivät ole agentin kontissa, eikä mallin vaihto vaadi uutta imagea |
| Työkalut | MCP | Työkalut erillisinä palveluina (toteutettu). Ajoympäristö kytkeytyy konfiguraation palvelimiin, ja valvonta päästää läpi vain specin myöntämät kutsut. |
| Havainnointi | OpenTelemetry GenAI | OTLP-vienti alustan keräimeen |
| Ajoympäristö | OCI-image | Terraform-moduuli per kohde |

## Specin oikeudet infrassa

Test suite varmistaa, että ajoympäristö hylkää kielletyt kutsut. Factoryn tehtävä on rakentaa toinen kerros sen alle: agentin identiteetillä ei ole infratason oikeutta mihinkään, mitä spec ei myönnä.

| Specin kohta | Sovelluskerros (toteutettu) | Infrakerros (factory) |
|---|---|---|
| `tools[]` | `PolicyEnforcer` hylkää myöntämättömät | Vain myönnetyt MCP-palvelimet kytketään |
| `tools[].allow` | Argumentit tarkistetaan ennen kutsua | IAM-policy rajaa resurssit samoilla kuvioilla |
| `requires_approval` | Kutsu hylätään ilman hyväksyjää | Hyväksyntäpalvelu, johon agentilla ei ole kirjoitusoikeutta |
| `budgets` | Silmukka pysäyttää | Kiintiöt ja aikakatkaisut alustalla |

## Rajaus ensimmäiseen versioon

- **Yksi agenttityyppi:** tietolähteitä lukeva työkaluagentti (sama kuin referenssiagentti).
- **Yksi kohde kerrallaan.** Ensin paikallinen Compose, sitten Cloud Run. Alustariippumattomuus on todistettu vasta, kun sama image pyörii kahdessa kohteessa ilman muutoksia.
- **Generointi mallipohjista.** Vapaa koodigenerointi tulee myöhemmin, jos mallipohjat eivät riitä.

## Avoimet päätökset

| Päätös | Vaihtoehdot | Milloin ratkaistava |
|---|---|---|
| Ensimmäinen pilvikohde | Cloud Run (ehdotus), Kubernetes, Azure Container Apps | Ennen käyttöönottovaiheen toista kohdetta |
| Hallittujen agenttialustojen tuki | Oma sovitintyyppi tai ei lainkaan | Kun konttikohteet toimivat |
| Yhdyskäytävä agenttien eteen | Valmis tekniikka (Cloudflare Access, pilven API-yhdyskäytävä). Rekisteri ja portaali on toteutettu, ks. [idea](../docs/ideas/agenttiportaali.md). | Kun agentteja julkaistaan organisaation ulkopuolelle |
| Agenttien välinen identiteetti | Workload identity (SPIFFE), OAuth-delegointi | Ennen moniagenttitukea |
| Missä spec-rekisteri elää | Git-repo, erillinen palvelu | Ennen vaihetta 5 |
| Hyväksyntäpalvelun toteutus | Pull request, erillinen työjono | Ennen `requires_approval`-työkalujen tuotantokäyttöä |

Päätökset kirjataan hakemistoon [docs/adr](../docs/adr).
