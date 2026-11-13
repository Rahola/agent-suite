# ADR 0003: Yksi repo, neljä pakettia yksisuuntaisin riippuvuuksin

Tila: hyväksytty

## Konteksti

Repossa on kolme eri elinkaaren asiaa: yhteinen sopimus (Agent Spec ja trace), agentin ajoympäristö ja test suite. Neljäs, Agent Factory, on tulossa. Alkuperäinen toteutus piti kaiken yhdessä Python-paketissa, jossa test suite toi tyyppejä suoraan agenttisilmukan moduuleista.

Kysymys oli, pitäisikö test suite ja factory erottaa heti omiin repoihinsa.

## Päätös

Pidetään yksi repo, mutta jaetaan koodi itsenäisesti asennettaviin paketteihin:

| Paketti | Jakelunimi | Saa tuoda |
|---|---|---|
| `agent_spec` | `agentsuite-spec` | ei mitään repon sisältä |
| `agent_runtime` | `agentsuite-runtime` | `agent_spec` |
| `agent_testsuite` | `agentsuite-testsuite` | `agent_spec` |
| factory (tuleva) | | `agent_spec`; kutsuu test suitea putkessa |

Säännöt:

1. **Test suite ei tuo ajoympäristöä.** Kaikki, mitä se tarvitsee testattavalta agentilta, on määritelty paketissa `agent_spec` (`Target`, `ModelProvider`, `Trace`).
2. **Specin semantiikka on yhdessä paikassa.** Rajoitteiden täsmäys on metodi `ArgConstraint.matches`, jota sekä valvonta että test suite käyttävät.
3. **Rajat valvotaan koneellisesti.** `tests/test_architecture.py` lukee jokaisen paketin tuonnit ja kaatuu kielletystä suunnasta.
4. **Komentorivin valmiit kohteet ovat nimiä, eivät tuonteja.** `--target reference` ladataan ajon aikana merkkijonosta `agent_runtime.reference:reference`.

## Seuraukset

Hyvää:

- Spec-muutos ja sen vaikutukset ajoympäristöön ja testeihin tehdään yhdessä PR:ssä. Tämä on tärkeää niin kauan kuin spec muuttuu usein.
- Paketin irrottaminen omaan repoonsa on myöhemmin hakemiston siirto.
- Test suiten riippumattomuus on todennettu testillä, jossa agentti ei jaa koodia referenssitoteutuksen kanssa.

Huonoa:

- `agent_spec` sisältää muutakin kuin specin (trace ja sopimus). Jos nämä alkavat muuttua eri tahtiin, ne jaetaan omiksi paketeikseen.
- Paketteja ei julkaista pakettirekisteriin, joten ne asennetaan aina yhdessä tiedostolla `requirements-dev.txt`. Sisarpakettia ei saa asentaa rekisteristä nimen perusteella ennen kuin nimet on varattu.
- `ScriptedModel` on testiapuväline sopimuspaketissa. Se on siellä, koska sekä ajoympäristön testit että test suite tarvitsevat sitä, eikä kumpikaan saa riippua toisesta.

## Milloin repo jaetaan

Kun jokin näistä toteutuu:

- Agent Spec on ollut vakaa muutaman kuukauden ja saa version 1.0.
- Joku haluaa käyttää test suitea ilman tätä repoa.
- Factoryn IaC-moduulit tarvitsevat oman julkaisutahdin tai omat käyttöoikeudet.

Ensimmäisenä irtoaa `agent-spec`, koska kaikki muu riippuu siitä.

## Harkitut vaihtoehdot

- **Erilliset repot heti.** Hylätty: jokainen spec-muutos vaatisi kolme PR:ää ja versiojulkaisun, eikä factoryssa ole vielä koodia.
- **Yksi paketti, rajat vain sopimuksena.** Hylätty: rajat rikkoutuivat jo ensimmäisessä versiossa.
