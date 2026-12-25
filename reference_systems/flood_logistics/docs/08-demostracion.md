# 8. Demostración para posibles organizaciones

Guion de unos 15 minutos. Quien presenta usa una computadora y un celular, o dos ventanas del navegador.

## Lo que se dice al empezar

- Es un prototipo. Todos los datos son inventados y el sistema no acepta otros.
- Ninguna organización lo usa ni se comprometió a usarlo. No se probó en el terreno.
- Se armó con información pública. Venimos a saber en qué nos equivocamos.
- No reemplaza a las autoridades de emergencia. No decide evacuaciones ni dice si un camino es seguro.

## Preparación

1. Base nueva con `seed-demo`. Ya trae un pedido verificado de 40 bidones para el Refugio Ficticio Lapacho.
2. Ensaye una vez completo. Después empiece con otra base nueva.
3. Abra el celular como `demo-campo` con conexión, para que guarde los datos.
4. Tenga las capturas de pantalla del ensayo, por si falla la conexión del lugar.

## Recorrido

| Min. | Usuario | Qué mostrar | Qué decir |
|---|---|---|---|
| 0–2 | | Lo que se dice al empezar | |
| 2–4 | `demo-coordina` | El pedido verificado. **Proponer asignación** de 40 bidones | Todo pedido lleva artículo, cantidad, unidad y origen |
| 4–5 | `demo-autoriza` | **Autorizar asignación** | Recién ahora se reserva. Quien propone no puede autorizar |
| 5–7 | `demo-coordina`, después `demo-autoriza` | **Planificar despacho** por `RUTA-DEMO-1` con `demo-campo`. **Autorizar despacho** | Los informes de la ruta dicen «Sin verificar». La persona anota a quién consultó y responde por la decisión |
| 7–10 | `demo-campo`, en el celular | **Registrar salida**. Modo avión. **Informar entrega**: 700 litros, que son 35 de los 40 bidones, y el recibo. Cerrar el navegador y volver a abrirlo | Lo guardado sigue ahí. Al volver la señal se envía solo, una sola vez |
| 10–11 | `demo-verifica` | **Verificar entrega** | Quien informa no verifica. La evidencia es una referencia, no una foto |
| 11–12 | `demo-deposito` | **Rendir la carga**: 5 bidones devueltos o perdidos | Los faltantes no se esconden |
| 12–13 | `demo-coordina` | El pedido, con 5 bidones sin cubrir. **Informe** | Cada cifra sale del historial. No son resultados reales |
| 13–15 | | Preguntas | |

Si preguntan por dos personas que cambian lo mismo sin señal: el sistema guarda las dos versiones y una persona elige. Si preguntan por las chapas de la SEN: solo esos materiales esperan la habilitación municipal del sitio.

## Preguntas para la organización

1. ¿Cómo les llegan hoy los pedidos? ¿Quién los anota y dónde?
2. ¿Quién puede aprobar que salga mercadería? ¿Y si no está?
3. ¿Qué prueba de entrega usan? ¿Quién la guarda?
4. ¿Cómo llevan el stock? ¿Qué unidades usan?
5. ¿Cada cuánto cambia de lugar un refugio y cómo se enteran?
6. ¿Qué celulares usa la gente en el terreno? ¿Dónde se quedan sin señal?
7. ¿Qué parte de lo que vieron no serviría?

Anote las respuestas como dichas por la organización, con la fecha. No las cuente como comprobadas en el terreno.

## Lo que no se dice

- Que está listo para usarse, que lo usa alguien o que lo recomienda una institución.
- Que entrega ayuda más rápido o que ahorra dinero. No se midió.
- Que acepta datos reales. Antes hacen falta una organización responsable, la revisión de un abogado paraguayo y las demás condiciones del [modelo de amenazas](05-threat-model.md).
