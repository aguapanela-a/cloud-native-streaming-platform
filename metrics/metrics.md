# Métricas de referencia: plataforma de streaming inspirada en Netflix

> **Contexto:** estos son los valores a escala Netflix para los que se diseña la arquitectura (dimensionamiento, escalado, almacenamiento, disponibilidad). **No** son los valores de la simulación o prototipo, que corre a una escala mucho menor (ver sección final).

## Base del modelo
- Las cifras globales de Netflix se escalan a Latinoamérica: **18 %** de la audiencia de Netflix.
- Se despliega en **3 regiones**, con la carga repartida por población: **Brasil 74 % · Colombia 19 % · Chile 7 %**.
- La arquitectura debe permitir expandirse a más de 190 países sin cambiar el modelo de la aplicación.

## Carga total (LatAm)
| Métrica | Normal | Pico |
|---|---|---|
| Streams concurrentes | 3,91 M | 11,7 M |
| Peticiones | 122 M req/h (≈ 33.850 req/s) | 364 M req/h (≈ 101.000 req/s) |
| Relación pico/normal | 1x | ~3x |
| Duración del pico | — | 5 h continuas |
| Membresías | 58,5 M | — |

"Concurrente" se refiere a streams activos. No significa que todos los usuarios usen todos los servicios a la vez: quien está viendo contenido consume sobre todo la CDN y emite eventos de progreso.

## Carga por región
| Región | Membresías | Streams (normal / pico) | req/s (normal / pico) | Datos al lanzamiento |
|---|---|---|---|---|
| Brasil (74 %) | 43,3 M | 2,90 M / 8,66 M | 25.050 / 74.740 | 56 TB |
| Colombia (19 %) | 11,1 M | 0,74 M / 2,22 M | 6.430 / 19.190 | 14,4 TB |
| Chile (7 %) | 4,1 M | 0,27 M / 0,82 M | 2.370 / 7.070 | 5,3 TB |

Los picos de las tres regiones coinciden casi en el tiempo (UTC-5 / UTC-3), así que cada región se dimensiona para su propio pico.

## Tiempos de respuesta (p95)
| Tipo de petición | Normal | Pico |
|---|---|---|
| Auth, perfil, suscripción, API estándar | < 500 ms | < 1 s |
| Catálogo y búsqueda | < 1 s | < 2 s |
| Recomendaciones | < 2 s | < 4 s |
| Reproducción (primer frame) | < 2,5 s | < 5 s |
| Llamadas REST síncronas entre servicios | timeout de 500 ms | — |

## Disponibilidad
- **99,99 % mensual** en los servicios de cara al cliente.
- Caída no planificada máxima: **4,3 min/mes**.

## Datos
- Volumen al lanzamiento: **75,6 TB**.
- Crecimiento: **≈ 18,7 PB/año** (datos brutos generados, no almacenamiento neto).
- Catálogo: al menos **8.500 títulos** (base de metadata pequeña).

## Relación lectura/escritura por servicio
| Servicio | Lectura / Escritura | Origen |
|---|---|---|
| User Behavior (historial y eventos) | 10 % / 90 % | Netflix (historial ≈ 9:1 escrituras) |
| Catalog, Recommendation, Content | ~95 % / 5 % | Estimado |
| Membership | ~90 % / 10 % | Estimado |
| User Management, Auth | ~80 % / 20 % | Estimado |
| Payment | ~50 % / 50 % | Estimado |

## Servicios y almacenamiento
| Servicio | Estado | Almacenamiento | Consistencia |
|---|---|---|---|
| User Management | Stateless | RDBMS | Fuerte |
| Membership Management | Stateless | RDBMS | Fuerte |
| Payment Service | Stateless + transacciones | RDBMS | Fuerte |
| Playback Service | Stateless | — | — |
| Catalog Service | Stateless | — | — |
| Content Management | Stateless | RDBMS (metadata) + object storage (video e imágenes) | Fuerte |
| User Behavior | Consumidores stateless | NoSQL key-value | Eventual |
| Reports Service | Workers | RDBMS | Eventual |
| Event Broker | Stateful | Retención de mensajes (entrega at-least-once) | — |
| Externos: Identity Provider, Streaming/CDN, Recommendation Engine, Payment Gateway | — | Los define cada proveedor | — |

Métricas para el autoscaling: volumen de peticiones, latencia p95, CPU y memoria. En el broker y User Behavior, además, profundidad de cola y antigüedad del evento más viejo.

## Simulación (solo como aclaración)
El prototipo se prueba a escala **1:1000** de los valores anteriores: ≈ 34 req/s en normal, ≈ 101 req/s en pico, entre 3.900 y 11.700 usuarios virtuales, y un pico comprimido a 15–30 min. Se conservan las proporciones (pico de 3x, reparto 74/19/7, lectura/escritura por servicio) y los objetivos p95.