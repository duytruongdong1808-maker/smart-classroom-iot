# Topic 10 presentation outline

1. **Low-power design for the smart classroom** — Research questions and UNO #1 scope. Visual: two-node system diagram.
2. **Where energy goes** — CPU, radio, sensors and board leakage contribute across time. Visual: annotated current trace.
3. **Energy and average current** — Integrate power and weight each state by its duration. Visual: active/sleep timing bars with formula.
4. **MCU power modes** — Compare idle, sleep, deep sleep and hibernation. Visual: retention versus current table.
5. **ESP32-S3 mapping** — Contrast modem, light and deep sleep with conditional datasheet currents. Visual: power-domain diagram.
6. **A Cortex-M comparison** — STM32L4 Sleep, Stop, Standby and Shutdown follow the same retention pattern. Visual: state ladder.
7. **Wake latency versus energy** — Lost state, clocks and radio initialization increase wake cost. Visual: latency/current trade-off curve.
8. **Break-even time** — Illustrate the assumed 10 mJ transition yielding roughly 13 s. Visual: two energy lines crossing.
9. **Duty-cycled lifetime** — Compare four intervals under stated hypothetical loads. Visual: life versus log interval plot.
10. **Battery and sleep floor** — Explain usable capacity, conversion and board leakage. Visual: battery-to-load power tree.
11. **Hardware techniques** — Choose low-Iq regulation, load switches and appropriate pull-ups. Visual: power-gated sensor circuit.
12. **Software techniques** — Use RTC retention, interrupt wake, batching and adaptive intervals. Visual: wake/sample/transmit/sleep cycle.
13. **Our three strategies** — Baseline, light sleep and deep sleep use timer and PIR options. Visual: aligned timeline comparison.
14. **Measurement plan and limits** — Integrate battery-line current; report board versus chip and flag stale telemetry. Visual: high-side measurement setup and empty results table.
15. **Conclusions and references** — Show the energy/latency trade-off and distinguish predictions from measurements. Visual: summary with vendor-source links.
