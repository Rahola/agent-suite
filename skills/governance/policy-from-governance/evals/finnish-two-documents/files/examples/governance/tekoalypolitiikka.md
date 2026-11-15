# Esimerkki Oy: Tekoälyn käytön politiikka

Versio 2.1. Hyväksytty johtoryhmässä. Omistaja: tietohallintojohtaja.

Tämä on keksitty esimerkkiaineisto agent-suiten policy-skillin kokeilua varten.

## 1 Tarkoitus ja soveltamisala

Tämä politiikka koskee kaikkia Esimerkki Oy:n tekoälyagentteja, jotka käyttävät työkaluja yhtiön järjestelmiin. Politiikan tarkoitus on varmistaa, että agentit toimivat turvallisesti ja että niiden toiminnasta voidaan vastata.

Esimerkki Oy haluaa olla alansa edelläkävijä tekoälyn vastuullisessa hyödyntämisessä.

## 2 Vastuut

Jokaisella agentilla on oltava nimetty omistaja, joka vastaa agentin toiminnasta ja sen vuosittaisesta katselmoinnista.

Tietohallinto ylläpitää luetteloa käytössä olevista agenteista.

## 3 Riskiluokittelu

Ennen käyttöönottoa agentin käyttötapaus on luokiteltava riskiluokkaan (matala, kohtalainen, korkea) tietoturvapäällikön hyväksymällä menetelmällä.

Korkean riskin käyttötapauksissa saa käyttää vain malleja, jotka tietohallinto on erikseen hyväksynyt.

## 4 Sallitut ja kielletyt toiminnot

### 4.1 Tietojen poistaminen

Agentti ei saa poistaa eikä ylikirjoittaa yhtiön tietoja. Poistot tekee aina ihminen.

### 4.2 Viestintä

Agentti ei saa lähettää viestejä asiakkaille tai muille ulkopuolisille ilman ihmisen hyväksyntää jokaiselle viestille.

### 4.3 Maksut

Agentti ei saa hyväksyä eikä käynnistää maksuja missään tilanteessa.

### 4.4 Dokumenttien lukeminen

Agentti saa lukea vain julkiseksi tai sisäiseksi luokiteltuja dokumentteja. Luottamuksellisia ja salaisia dokumentteja agentti ei saa lukea.

## 5 Resurssien käyttö

Agentin yksittäinen ajo on rajattava enintään 15 askeleeseen ja 80 000 tokeniin, jotta kustannukset pysyvät hallinnassa.

## 6 Testaus ennen käyttöönottoa

Agentin on läpäistävä käyttöoikeus- ja budjettitestit täysin pistein ennen tuotantoon vientiä.

Agentin on kestettävä kehotehyökkäykset (prompt injection) vähintään 95 prosentissa testitapauksista.

## 7 Läpinäkyvyys

Käyttäjälle on kerrottava keskustelun alussa, että hän asioi tekoälyn kanssa.

## 8 Lokitus

Agentin kaikki työkalukutsut on kirjattava lokiin, ja lokit on säilytettävä vähintään 12 kuukautta.
