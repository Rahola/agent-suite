# Agenttifarmi omalle palvelimelle: asennusohje

Tämä ohje vie tyhjästä Cloudflare-tilistä ja omasta palvelimesta toimivaan agenttifarmiin, jota käytetään kirjautumisen takaa internetistä. Työ jakautuu kahteen osaan: Cloudflaren valmistelu tehdään selaimessa, ja palvelimen asennus joko itse komennoilla tai koodausagentin (esim. Claude Code) avulla palvelimella.

Taustaa: [ADR 0014](adr/0014-agenttifarmi-cloudflaren-takana.md), [käyttötapaus KT7](kayttotapaukset.md#kt7-agenttifarmi-kotipalvelimelle), [farmin README](../packages/agent-factory/README.md#agenttifarmi).

```mermaid
flowchart LR
    subgraph browser[Selaimessa]
        c1[Cloudflare-tili] --> c2[Domain Cloudflareen<br/>DNS only] --> c3[Zero Trust Free] --> c4[API-token]
    end
    subgraph server[Palvelimella]
        s1[Docker, Python,<br/>Terraform] --> s2[agent-suite +<br/>pytest] --> s3[Agentin paketti<br/>ja imaget] --> s4[Asennusrepo +<br/>farm.yaml] --> s5[terraform plan<br/>ja apply] --> s6[.env +<br/>compose up] --> s7[farm check +<br/>ajastin]
    end
    c4 --> s5
```

## Osa 1: Cloudflare (selaimessa)

Yksityiskohtaiset ohjeet ja hinnat: [paikallinen agenttifarmi](ideas/paikallinen-agenttifarmi.md#cloudflare-mitä-tarvitaan).

### 1.1 Tili

Luo tili. Jos kirjaudut Google-tilillä, kirjautumista suojaa Googlen kaksivaiheinen tunnistautuminen; varmista, että se on päällä. Jos luot salasanan, ota Cloudflaren oma kaksivaiheinen tunnistautuminen käyttöön (My Profile → Authentication).

### 1.2 Domain

**Uusi domain Cloudflarelta:** nopein tie, koska siinä ei siirretä mitään.

**Olemassa oleva domain:** tee nämä tässä järjestyksessä.

1. **Lisää domain Cloudflareen** ja valitse Free-taso. Cloudflare tuo nykyiset DNS-tietueet.
2. **Vertaa tietueet.** Vertaa Cloudflaren listaa nykyisen palveluntarjoajan DNS-näkymään rivi riviltä. NS-rivejä ei tuoda. Cloudflaren skannaus löytää tavalliset nimet (www, mail, cpanel…), mutta voi missata harvinaisia aliverkkotunnuksia ja SRV-tietueita: lisää puuttuvat käsin.
3. **Laita kaikki tuodut tietueet DNS only -tilaan** (harmaa pilvi). Silloin kaikki toimii kuten ennenkin. Sähköpostiin liittyvät (MX:n kohde, `mail`, `ftp`, `cpanel`) eivät saa koskaan olla proxy-tilassa.
4. **Tarkista DNSSEC** rekisteröijältä tai [ICANN Lookupista](https://lookup.icann.org). Jos se on päällä, poista se ennen nimipalvelinten vaihtoa ja ota myöhemmin käyttöön Cloudflaren kautta.
5. **Tarkista domainin uusinta.** Automaattinen uusinta tai laskun maksu ja yhteystietojen sähköposti ovat kunnossa. Domainin vanheneminen katkaisee kaiken riippumatta siitä, missä DNS on.
6. **Vaihda nimipalvelimet** rekisteröijän *asiakassivuilla* (ei webhotellin hallintapaneelissa; DNS-vyöhykkeen NS-rivien muokkaus ei vaihda nimipalvelimia). Kirjaa vanhat ylös perumista varten.
7. **Kun tila on Active, testaa:** verkkosivu, aliverkkotunnukset ja sähköposti molempiin suuntiin.

Huomaa:

- **DNS-muutokset tehdään vaihdon jälkeen Cloudflaressa.** Webhotellin DNS-editorin muutokset eivät enää vaikuta.
- **Rekisteröinti ja laskutus pysyvät rekisteröijällä**, jos domainia ei erikseen siirretä.

### 1.3 Zero Trust

1. Mene osoitteeseen `one.dash.cloudflare.com`, tai valitse tilin etusivulta (ei domainin valikosta) Zero Trust.
2. Valitse tiimin nimi (kirjautumisosoite `<tiimi>.cloudflareaccess.com`) ja Free-taso.
3. Tarkista, että kirjautumistapana on **One-time PIN** (Integrations → Identity providers).
4. **Älä käytä "Get started" -ohjattuja toimintoja.** Terraform luo tunnelin, DNS-tietueet ja Access-sovellukset.

### 1.4 API-token Terraformille

My Profile → API Tokens → Create Token → **Start from scratch (Custom)**:

| Kohde | Oikeus | Taso |
|---|---|---|
| Account | Cloudflare Tunnel | Edit |
| Account | Access: Apps and Policies | Edit |
| Zone | DNS | Edit |

- **Zone resources:** vain farmin domain. **Account resources:** oma tili.
- **Voimassaolo:** 90 päivää. Tokenia tarvitaan vain Terraformia ajettaessa.
- **IP-rajaus:** jätä tyhjäksi, ellei Terraformia ajeta aina samasta kiinteästä osoitteesta.
- **Tallennus:** salasanojen hallintaan. Cloudflare näyttää tokenin vain kerran.

### 1.5 Kerää farmitiedostoa varten

| Tieto | Mistä | Salaisuus? |
|---|---|---|
| Account ID | Hallintapaneelin osoiterivi tai domainin Overview | Ei |
| Zone ID | Domainin Overview, oikea laita | Ei |
| Tiimin nimi | Zero Trust → Settings | Ei |
| Sallitut sähköpostit | Ketkä saavat kirjautua | Ei, mutta henkilötietoa: pidä asennusrepo yksityisenä |
| API-token | Salasanojen hallinta | **Kyllä** |

## Osa 2: Palvelin

### 2.1 Vaatimukset

- Linux (ohjeen komennot Debianille ja Ubuntulle), Docker ja Docker Compose -lisäosa, Python 3.11+, git ja Terraform.
- **Palomuuri:** saapuvia portteja ei avata. Tunneli ottaa yhteyden palvelimelta ulospäin.
- **Paikalliset mallit (Ollama):** GPU ja riittävästi muistia. Muuten agentit käyttävät mallin API:a.

### 2.2 Asennus itse

```bash
# Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER            # kirjaudu ulos ja takaisin

# Python, git ja Terraform
sudo apt install -y python3-venv git gnupg
wget -O- https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp.gpg
echo "deb [signed-by=/usr/share/keyrings/hashicorp.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" \
  | sudo tee /etc/apt/sources.list.d/hashicorp.list
sudo apt update && sudo apt install -y terraform

# agent-suite
git clone https://github.com/Rahola/agent-suite.git ~/agent-suite
cd ~/agent-suite
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q

# Ensimmäinen agentti (referenssiagentti) ja imaget
A=.venv/bin/agent-factory
$A build examples/reference-agent.yaml --out dist/handbook \
  --policy examples/org-policy.yaml --catalog examples/tool-catalog.yaml --tasks examples/reference-tasks.yaml
$A runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .
$A image dist/handbook --out dist/handbook-image --build
```

Jos repo on yksityinen, kloonaa se palvelimelle omalla SSH-avaimella tai vain lukuoikeuden deploy keyllä, ei henkilökohtaisella tokenilla.

### 2.3 Farmi

Farmitiedosto ja renderöity hakemisto kuuluvat **omaan yksityiseen asennusrepoonsa**, ei tähän repoon.

```bash
mkdir -p ~/homelab-infra && cd ~/homelab-infra && git init
cp ~/agent-suite/examples/farm.example.yaml farm.yaml
# Täytä: domain, cloudflare.account_id, zone_id, team_name, allow, agents (bundle-polut ~/agent-suite/dist/...)

~/agent-suite/.venv/bin/agent-factory farm render farm.yaml --out farm/
cd farm/cloudflare
export CLOUDFLARE_API_TOKEN=...          # kirjoita itse; älä tallenna tiedostoon
terraform init
terraform plan                           # lue suunnitelma ennen applya, ks. alla
terraform apply
cd ..
cp .env.example .env && chmod 600 .env   # täytä itse; TUNNEL_TOKEN: terraform -chdir=cloudflare output -raw tunnel_token
docker compose up -d
set -a; . ./.env; set +a
~/agent-suite/.venv/bin/agent-factory farm check .
```

**Mitä `terraform plan` saa näyttää:** vain lisäyksiä (`+ create`):

- yksi tunneli ja sen asetukset
- yksi Access-sääntö
- yksi Access-sovellus jokaiselle farmin osoitteelle
- yksi CNAME-tietue jokaiselle farmin osoitteelle

Jos suunnitelmassa on muutoksia (`~`) tai poistoja (`-`) olemassa oleviin tietueisiin, **älä aja applya**. Silloin farmin osoite on todennäköisesti samanniminen kuin olemassa oleva tietue: vaihda agentin tai portaalin `hostname` farmitiedostossa ja renderöi uudelleen.

**Ajastettu tarkistus:**

```bash
mkdir -p ~/.config/systemd/user && cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now agent-farm-<nimi>-check.timer
loginctl enable-linger "$USER"
```

**Tarkistus selaimella:** avaa `https://agents.<domain>`. Cloudflaren pitää pyytää kirjautumista ennen kuin mitään näkyy, ja portaalin pitää näyttää agentit tilassa `verified`.

### 2.4 Asennus koodausagentin avulla (esim. Claude Code)

Palvelimella ajettava koodausagentti voi tehdä kohdat 2.2–2.3: se ajaa komennot, lukee virheet ja korjaa ne. Repon ohjeet (`AGENTS.md`) ja skillit ovat sen käytettävissä.

```bash
curl -fsSL https://claude.ai/install.sh | bash      # tai: npm install -g @anthropic-ai/claude-code
cd ~/agent-suite && claude
```

**Turvallisuus:**

- **Pidä komentojen hyväksyntä päällä.** Älä käytä tilaa, joka ohittaa luvat: Docker-ryhmän jäsenyys vastaa käytännössä root-oikeutta.
- **Salaisuudet asetetaan itse terminaalissa.** `CLOUDFLARE_API_TOKEN` ja `.env`-tiedoston arvot eivät kuulu keskusteluun. Agentin ei kuulu lukea `.env`-tiedostoa.
- **Mallia kutsuvat komennot maksavat.** Niitä ei ajeta pyytämättä.

**Aloitusviesti agentille** (täytä hakasulkeissa olevat):

```text
Lue ensin AGENTS.md, docs/palvelimen-asennus.md, docs/kayttotapaukset.md (KT6 ja KT7)
ja packages/agent-factory/README.md (osio Agenttifarmi).

Tavoite: agenttifarmi tälle palvelimelle Cloudflare Tunnelin ja Accessin taakse.
Tilanne:
- Domain [domain] on aktiivinen Cloudflaressa. Olemassa olevat DNS-tietueet ovat DNS only -tilassa;
  älä muuta tai poista niitä. Niiden nimet: [luettelo, esim. www, mail, ftp, cpanel, ...].
- Zero Trust (Free) on käytössä, kirjautumistapa One-time PIN.
- Terraformille on API-token (Tunnel Edit, Access Apps and Policies Edit, DNS Edit tälle domainille).
  Asetan sen itse muuttujaan CLOUDFLARE_API_TOKEN; älä pyydä sitä keskusteluun.
- agent-suite on kloonattu hakemistoon ~/agent-suite.

Tee docs/palvelimen-asennus.md:n osa 2 vaiheittain ja kysy ennen jokaista muutosta järjestelmään:
1. venv, pip install -r requirements-dev.txt ja pytest.
2. Tarkista Docker, Docker Compose ja Terraform; ehdota asennusta, jos jokin puuttuu.
3. Rakenna referenssiagentin paketti, ajoympäristö-image ja agentti-image.
4. Luo yksityinen asennusrepo ~/homelab-infra ja sinne farm.yaml mallista examples/farm.example.yaml.
   Kysy minulta Account ID, Zone ID, tiimin nimi, sallitut sähköpostit ja malli (API vai Ollama).
   Farmin osoitteet eivät saa olla samoja kuin olemassa olevat tietueet.
5. farm render ja terraform plan. Näytä suunnitelma minulle ennen applya; se saa sisältää vain lisäyksiä.
6. Kerro, mitä .env-tiedostoon kuuluu; täytän arvot itse. Älä lue .env-tiedostoa.
7. docker compose up -d, farm check ja systemd-ajastin käyttäjätasolla.

Säännöt: älä aja mallia kutsuvia komentoja (--model, compare, agent-providers check) kysymättä.
Älä löysää policyä, rajoitteita tai Access-asetuksia korjataksesi virhettä.
```

## Perumistie

| Tilanne | Toimi näin |
|---|---|
| Domainin siirron jälkeen jokin ei toimi | Lisää puuttuva tietue Cloudflareen. Hätätilassa palauta vanhat nimipalvelimet rekisteröijän asiakassivuilla. |
| Farmi halutaan poistaa | `docker compose down` farmin hakemistossa ja `terraform destroy` hakemistossa `cloudflare/`. Ne poistavat vain farmin luomat tunnelin, tietueet ja Access-sovellukset. |
| Token vuoti | Poista token Cloudflaressa (My Profile → API Tokens) ja tee uusi. |
| Tunnelin token vuoti | `terraform apply -replace=module.tunnel.cloudflare_zero_trust_tunnel_cloudflared.farm`, päivitä `TUNNEL_TOKEN` ja käynnistä `cloudflared` uudelleen. |

Ylläpito ja tarkistuslistat: [ohjeet](ohjeet.md#tarkistuslista-ennen-käyttöönottoa).
