---
version: 1
slug: "src-app-jsx"
primary_target: "src/App.jsx"
related_targets: ["src/App.css","src/componentes/PantallaPanel.jsx"]
---

# Surface brief: TTDH Automation (app completa)

Modo: Operate. Rediseño visual de toda la app (menú lateral, Dashboard, Ingesta, Casos TGR, Excepciones, Análisis IA, Cruce Banco). Usuario: analista de operaciones de Banco Genérico, escritorio, uso diario. Se conservan textos, terminología y funciones; cambia apariencia, jerarquía y orden visual. Decisión sin resolver: no hay logo oficial (monograma "TT" provisional).

## Direction contract

THESIS: Cada informe llega sellado, como en una oficina de partes, y su estado se estampa sobre él con fecha: nada desaparece, todo queda con motivo y hora. Rehúsa el panel de KPI grandes en tarjetas iguales: la tabla de trabajo manda y el sello es el estado.

OWN-WORLD: Riel lateral azul noche (#16233F) y trabajo sobre gris frío (#F5F6F8) con tablas blancas; tinta de timbre violeta-azul (#3D3A9E) para el estado neutro, rojo (#B3261E) para error o revisión y verde (#1F7A46) para procesado o descontado. Sans de oficina (Public Sans) y monoespaciada solo para fechas, RUT y montos. El sello es una etiqueta de borde 2px, mayúsculas, con fecha en monoespaciada; sin textura ni rotación. Barras de largo exacto para montos. Acciones irreversibles aisladas con espacio vacío y contorno rojo.

STORY: El analista abre la app, ve de inmediato qué informe llegó, en qué estado quedó y cuál necesita su mano; confía en que cada cifra tiene fecha y motivo; descarga el informe a la TGR sin buscar.

FIRST VIEWPORT: Desktop 1440x900. Riel de 232px a la izquierda con el nombre y las seis secciones. A la derecha, título "Dashboard" y, de inmediato, la franja del último informe con su sello (nombre, canal, deudores, a descontar). Debajo, una fila compacta de cinco indicadores (no tarjetas hero) y la tabla de informes con sellos de estado y barra de descontado; abajo, las acciones: descargar informe a la TGR (primaria), avisos a clientes (secundaria) y "Descartar" aislado a la derecha.

FORM: Oficina de partes (el timbre fechador de recepción), posición 5 de siete candidatos propios (cuadratura de cierre, cartola bancaria, línea de proceso tipo Metro, legajo de expediente, oficina de partes, formularios SII, libro de caja); seed: seed:14903be5d2b2df51

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
