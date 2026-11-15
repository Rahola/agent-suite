# ADR 0012: Skillit agenttineutraaleina, oma rekisteri ja asennin

Tila: hyväksytty. Korvaa ADR 0007:n ja ADR 0009:n maininnat skillien sijainnista (`.claude/skills/`).

## Konteksti

Suunnitteluvaiheen skillit olivat hakemistossa `.claude/skills/`, josta vain Claude Code lataa ne. Ajoympäristö ja testit ovat mallista ja agentista riippumattomia, mutta suunnitteluputki toimi käytännössä vain Claude Codella. Lisäksi skillien viitetiedostot (`references/`) eivät kulje mukana agenteille, jotka saavat vain yhden tiedoston.

## Päätös

1. **Skillit ovat hakemistossa `skills/<kategoria>/<id>/`.** Jokainen on yksi itsenäinen `SKILL.md`; viitteet on sulautettu liitteiksi samaan tiedostoon.
2. **Frontmatter kuvaa skillin agentista riippumatta:** `name`, `version`, `description`, `category`, `tags`, `agents`, `requires_tools`.
3. **`skills/registry.yaml`** luettelee skillit. `agents` tarkoittaa agentteja, joilla skill on **ajettu ja tarkistettu**, ei agentteja, joilla se teoriassa toimisi.
4. **Claude Code lataa skillit tässä repossa symlinkeistä** `.claude/skills/<id>` → `skills/<kategoria>/<id>`. Varmistettu Claude Coden headless-ajolla.
5. **Oma asennin `tools/skills.py`** (Python, ei riippuvuuksia repon ulkopuolelle): `install` kohteisiin `claude-code`, `generic` ja `cursor`, `print` liitettäväksi mihin tahansa agenttiin, `list` ja `check`. Kehitystiedostoja (`evals/`) ei asenneta.
6. **Kokeilemattomalle agentille asennus vaatii `--unverified`.**
7. **Malli on yleinen, toteutus oma.** Rakenne noudattaa samaa ajatusta kuin muut agenttineutraalit skillikokoelmat, mutta tämä repo ei riipu yhdestäkään niistä.

## Seuraukset

Hyvää:

- Suunnitteluputken voi ajaa millä tahansa agentilla, joka osaa lukea ohjeen ja ajaa komentoja.
- Yksi totuuden lähde: skill on yhdessä tiedostossa, ja `check` sekä testi pitävät rekisterin, frontmatterin ja linkit synkronissa.
- Rekisteri kertoo rehellisesti, mitä on varmistettu.

Huonoa:

- **Symlinkit eivät toimi Windowsissa oletuksena.** Windowsissa Git luo symlinkin tilalle tekstitiedoston, jolloin Claude Code ei näe skillejä tässä repossa. Kierto: `python tools/skills.py install --all --agent claude-code`, tai Gitin `core.symlinks` päälle.
- **Yksi pitkä tiedosto per skill.** Liitteet kasvattavat `SKILL.md`:tä (noin 200–280 riviä), ja agentti lukee kaiken kerralla.
- **Cursor-kohde on kokeilematon.** Säännön muoto on tehty Cursorin dokumentoidun `.mdc`-muodon mukaan, mutta sitä ei ole ajettu Cursorilla.
- **Asennettu kopio voi vanhentua** suhteessa repoon ja sen työkaluihin. `version`-kenttä kertoo, mikä versio on asennettu.

## Harkitut vaihtoehdot

- **Skillit jäävät `.claude/skills/`-hakemistoon ja `AGENTS.md` ohjaa muut agentit.** Hylätty: sijainti viestii yhden agentin työkalua, ja viitetiedostot eivät kulje.
- **Kopiot, joita testi pitää synkronissa.** Hylätty: sama sisältö kahdessa paikassa.
- **Toisen repon asentimien käyttö.** Hylätty: tämä repo ei saa riippua toisesta skillikokoelmasta.
