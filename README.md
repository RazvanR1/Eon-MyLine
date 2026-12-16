<img src="custom_components/myline/brand/icon.png" width="96" alt="Myline">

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

### HACS
1. HACS → meniul cu trei puncte → *Custom repositories* → adaugă `https://github.com/RazvanR1/Eon-MyLine`, categoria *Integration*.
2. Instalează **Myline (E.ON România)** și repornește Home Assistant.

### Manual
Copiază folderul `custom_components/myline` în `config/custom_components/` și repornește.

## Configurare
*Setări → Dispozitive și servicii → Adaugă integrare → Myline*. Introdu emailul și parola de Myline. Dacă ai verificarea în 2 pași, introduci codul primit. Apoi alegi contractele.

Din *Configurează* poți schimba cât de des se actualizează datele (implicit la 6 ore). Arhivele (facturi achitate, plăți, istoric) se reîncarcă o dată pe zi.

## Depanare
Activează jurnalul detaliat:

```yaml
logger:
  logs:
    custom_components.myline: debug
```

Din pagina integrării poți descărca diagnosticarea: arată doar structura datelor, fără valori personale.
