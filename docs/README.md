# Dokumentaatio

Mistä aloittaa riippuu siitä, mitä olet tekemässä. Dokumentaatio on suomeksi; koodi, tunnisteet ja työkalun tulosteet ovat englanniksi.

## Dokumentit

| Dokumentti | Mitä siinä on | Lue, kun |
|---|---|---|
| [README](../README.md) | Mikä tämä on, paketit, pika-aloitus | Aloitat |
| [Käyttötapaukset](kayttotapaukset.md) | Kymmenen tilannetta alusta loppuun: kuka, mistä lähdetään, komennot, lopputulos | Haluat tehdä jotain tiettyä |
| [Palvelimen asennus](palvelimen-asennus.md) | Agenttifarmi omalle palvelimelle: Cloudflaren valmistelu, palvelimen asennus, asennus koodausagentin avulla, perumistie | Otat farmin käyttöön |
| [Käyttöohje](kayttoohje.md) | Asennus, komennot ja valitsimet, ongelmatilanteet | Ajat komentoja |
| [Ohjeet ja hyvät käytännöt](ohjeet.md) | Valintojen päätöspuut, specin ja policyn kirjoittaminen, salaisuudet, tarkistuslistat, ylläpito, mitä välttää | Teet päätöksiä tai valmistelet julkaisua |
| [Arkkitehtuuri](architecture.md) | Järjestelmä ympäristössään, paketit, elinkaari, artefaktit, ajonaikainen toiminta, kohteet, uhkamalli | Haluat ymmärtää rakenteen tai muuttaa koodia |
| [Päätökset (ADR)](adr/README.md) | Miksi asiat on tehty näin | Kyseenalaistat ratkaisun tai teet uuden |
| [Roadmap](roadmap.md) | Mitä on tehty ja mitä on tulossa | Suunnittelet jatkoa |
| [Ideat](ideas/) | Suunnitelmat, joita ei ole vielä toteutettu kokonaan | Mietit seuraavaa askelta |
| [AGENTS.md](../AGENTS.md) | Ohjeet koodausagentille | Annat työn agentille |

Pakettien omat README:t kertovat yksityiskohdat: [agent-spec](../packages/agent-spec/README.md), [agent-runtime](../packages/agent-runtime/README.md), [agent-providers](../packages/agent-providers/README.md), [agent-testsuite](../packages/agent-testsuite/README.md), [agent-factory](../packages/agent-factory/README.md). Factoryn kokonaissuunnitelma ja kohdealustat: [factory/README.md](../factory/README.md).

## Lukupolut roolin mukaan

```mermaid
flowchart LR
    subgraph gov[Governance-omistaja]
        g1[Käyttötapaus KT1] --> g2[Ohjeet: policyn<br/>kirjoittaminen] --> g3[agent-spec:<br/>Policy v0.1]
    end
    subgraph arch[Arkkitehti / suunnittelija]
        a1[Arkkitehtuuri] --> a2[Käyttötapaukset<br/>KT2–KT5] --> a3[Ohjeet: specin<br/>kirjoittaminen] --> a4[ADR:t]
    end
    subgraph ops[Ylläpitäjä]
        o1[Käyttötapaukset<br/>KT6–KT10] --> o2[Ohjeet: tarkistuslista<br/>ja ylläpito] --> o3[agent-factory<br/>README]
    end
    subgraph dev[Kehittäjä]
        d1[Käyttöohje] --> d2[Arkkitehtuuri:<br/>paketit ja saumat] --> d3[Pakettien<br/>README:t]
    end
```

| Rooli | Ensin | Sitten | Syvemmälle |
|---|---|---|---|
| Governance-omistaja | [KT1](kayttotapaukset.md#kt1-organisaation-policy-governance-dokumenteista) | [Policyn kirjoittaminen](ohjeet.md#policyn-kirjoittaminen) | [Policy v0.1](../packages/agent-spec/README.md#organisaation-policy-v01), [ADR 0005](adr/0005-organisaation-policy.md), [ADR 0007](adr/0007-policy-dokumenteista-skillilla.md) |
| Arkkitehti, agentin suunnittelija | [Arkkitehtuuri](architecture.md) | [KT2–KT5](kayttotapaukset.md#kt2-uusi-agentti-tarpeesta), [specin kirjoittaminen](ohjeet.md#specin-kirjoittaminen) | [Agent Spec](../packages/agent-spec/README.md), [test suite](../packages/agent-testsuite/README.md) |
| Ylläpitäjä | [KT6–KT10](kayttotapaukset.md#kt6-allekirjoitettu-julkaisu-omalle-koneelle) | [Tarkistuslista](ohjeet.md#tarkistuslista-ennen-käyttöönottoa), [ylläpito](ohjeet.md#ylläpito) | [agent-factory](../packages/agent-factory/README.md), [ADR 0013](adr/0013-pilvikohde-rekisteri-ja-allekirjoitus.md), [ADR 0014](adr/0014-agenttifarmi-cloudflaren-takana.md) |
| Kehittäjä | [Käyttöohje](kayttoohje.md) | [Paketit ja saumat](architecture.md#paketit-ja-riippuvuudet) | Pakettien README:t, [AGENTS.md](../AGENTS.md) |

## Kaaviot

Kaaviot on kirjoitettu Mermaid-muodossa, jonka GitHub piirtää suoraan. Ne ovat tekstiä, joten ne päivitetään samassa muutoksessa kuin koodi.

| Kaavio | Dokumentti |
|---|---|
| Järjestelmä ympäristössään | [Arkkitehtuuri](architecture.md#järjestelmä-ympäristössään) |
| Paketit ja riippuvuudet | [Arkkitehtuuri](architecture.md#paketit-ja-riippuvuudet) |
| Elinkaari ja portit | [Arkkitehtuuri](architecture.md#elinkaari-tarpeesta-ajossa-olevaan-agenttiin) |
| Artefaktien ketju | [Arkkitehtuuri](architecture.md#artefaktit-ja-niiden-tarkistus) |
| Pyyntö alusta loppuun (sekvenssi) | [Arkkitehtuuri](architecture.md#yksi-pyyntö-alusta-loppuun) |
| Testauksen rakenne | [Arkkitehtuuri](architecture.md#testauksen-arkkitehtuuri) |
| Käyttöönottokohteet: compose, farmi, Cloud Run | [Arkkitehtuuri](architecture.md#käyttöönottokohteet) |
| Luottamusrajat | [Arkkitehtuuri](architecture.md#luottamusrajat-ja-uhkamalli) |
| Käyttötapausten yleiskuva ja kulut | [Käyttötapaukset](kayttotapaukset.md) |
| Mihin käyttöönotto, millä mallilla (päätöspuut) | [Ohjeet](ohjeet.md#valintojen-tekeminen) |
| Test suiten toiminta | [agent-testsuite](../packages/agent-testsuite/README.md) |
| Agenttifarmi | [agent-factory](../packages/agent-factory/README.md#agenttifarmi) |
