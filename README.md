<img src="custom_components/myline/brand/icon.png" width="96" alt="Myline">

# Myline (E.ON România) for Home Assistant

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/razvanr1)
[![Revolut](https://img.shields.io/badge/Revolut-support-191C1F?logo=revolut&logoColor=white)](https://revolut.me/mirceah6ec)

**[English](#english) · [Română](#română)**

<a id="english"></a>

Unofficial integration that brings the data from your **E.ON Myline** account into Home Assistant: meter reading, invoices, payments, consumption and the consumption agreement. You can also submit your meter reading straight from Home Assistant.

> Personal, independent project. Not affiliated with E.ON România.

## What you get

For every contract you pick, a device "Myline xxxx" is created with:

| Entity | What it shows |
|---|---|
| Meter reading | latest known reading (usable in the Energy dashboard) |
| Self-reading window | on while you can submit a reading, with start and end dates |
| Reading to send + Send reading | type the reading and press the button |
| Amount due | balance to pay, in RON |
| Unpaid invoices | how many, with the list in attributes |
| Overdue invoices | on if any invoice is past its due date |
| Due date / Days until due | date and days left, or "Nicio factură de plată" (nothing to pay) / "Întârziată cu N zile" (N days overdue) |
| Last invoice / Paid invoices | amount of the latest invoice and the archive |
| Last payment / Paid this year | your payments |
| Last month usage / Usage this year | from the Myline consumption chart |
| Reading history | monthly readings from recent years |
| Agreement this month | quantity from the consumption agreement |
| Contract | product, POD, address, price, distributor, inspection/revision dates |

There is also a `myline.trimite_index` action (device + value) for automations.

## Installation

### HACS / Marketplace
1. Marketplace → three-dot menu → *Custom repositories* → add `https://github.com/RazvanR1/Eon-MyLine`, category *Integration*.
2. Install **Myline (E.ON România)** and restart Home Assistant.

### Manual
Copy the `custom_components/myline` folder into `config/custom_components/` and restart.

## Setup
*Settings → Devices & services → Add integration → Myline*. Enter your Myline email and password. If two-step verification is on, enter the code you receive. Then pick your contracts.

The session is kept alive automatically, so you only enter the code once. If Home Assistant is off for a long time and the session expires, you are asked to sign in again (one code).

Under *Configure* you can change how often data refreshes (default every 6 hours). Archives (paid invoices, payments, history) reload once a day.

## Troubleshooting
Enable debug logging:

```yaml
logger:
  logs:
    custom_components.myline: debug
```

From the integration page you can download diagnostics: they show only the data structure, without personal values.

---

<a id="română"></a>

# Myline (E.ON România) pentru Home Assistant


Integrare neoficială care aduce în Home Assistant datele din contul tău **E.ON Myline**: indexul contorului, facturile, plățile, consumul și convenția de consum. Poți trimite și autocitirea direct din Home Assistant.

> Proiect personal, independent. Nu este afiliat cu E.ON România.

## Ce primești

Pentru fiecare contract ales apare un dispozitiv „Myline xxxx” cu:

| Entitate | Ce arată |
|---|---|
| Index contor | ultimul index cunoscut (poate fi folosit în panoul Energie) |
| Perioadă de autocitire | pornit când poți trimite indexul, cu datele de început și sfârșit |
| Index de trimis + Trimite indexul | scrii indexul și apeși butonul |
| De plată | soldul de plată în RON |
| Facturi neachitate | numărul lor, cu lista în atribute |
| Facturi întârziate | pornit dacă ai facturi trecute de scadență |
| Scadență / Zile până la scadență | data și zilele rămase, sau „Nicio factură de plată” / „Întârziată cu N zile” |
| Ultima factură / Facturi achitate | valoarea ultimei facturi și arhiva |
| Ultima plată / Plătit anul acesta | plățile tale |
| Consum ultima lună / Consum anul acesta | din graficul de consum Myline |
| Istoric indexuri | indexurile lunare din ultimii ani |
| Convenție luna aceasta | cantitatea din convenția de consum |
| Contract | produs, POD, adresă, preț, distribuitor, date verificare/revizie |

Există și serviciul `myline.trimite_index` (dispozitiv + valoare), util în automatizări.

## Instalare

### HACS / Marketplace
1. HACS → meniul cu trei puncte → *Custom repositories* → adaugă `https://github.com/RazvanR1/Eon-MyLine`, categoria *Integration*.
2. Instalează **Myline (E.ON România)** și repornește Home Assistant.

### Manual
Copiază folderul `custom_components/myline` în `config/custom_components/` și repornește.

## Configurare
*Setări → Dispozitive și servicii → Adaugă integrare → Myline*. Introdu emailul și parola de Myline. Dacă ai verificarea în 2 pași, introduci codul primit. Apoi alegi contractele.

Sesiunea e ținută activă automat, deci codul îl introduci o singură dată. Dacă Home Assistant stă oprit mult timp și sesiunea expiră, ți se cere reconectarea (un singur cod).

Din *Configurează* poți schimba cât de des se actualizează datele (implicit la 6 ore). Arhivele (facturi achitate, plăți, istoric) se reîncarcă o dată pe zi.

## Depanare
Activează jurnalul detaliat:

```yaml
logger:
  logs:
    custom_components.myline: debug
```

Din pagina integrării poți descărca diagnosticarea: arată doar structura datelor, fără valori personale.
