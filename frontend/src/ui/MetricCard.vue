<script setup lang="ts">
import type { Component } from "vue";
defineProps<{ label: string; icon: Component; color: string; value: string }>();
</script>
<template>
  <article class="metric card" :class="[color, { large: value.length > 9 }]">
    <span class="sticker"><component :is="icon" /></span>
    <div class="metric-copy">
      <h2>{{ label }}</h2>
      <div class="number" :class="{ long: value.length > 5 }">{{ value }}</div>
      <slot />
    </div>
  </article>
</template>
<style scoped>
.berry {
  --metric-ink: var(--brand);
  --paper: var(--tint);
  --wash: var(--berry);
}
.mint {
  --metric-ink: var(--ok);
  --paper: var(--mint);
  --wash: var(--ok);
}
.lilac {
  --metric-ink: var(--lilac);
  --paper: var(--lilac-bg);
  --wash: var(--lilac);
}
.peach {
  --metric-ink: var(--orange);
  --paper: var(--peach);
  --wash: var(--orange);
}
.metric {
  display: flex;
  align-items: center;
  gap: clamp(11px, 1.28cqi, 16px);
  padding: clamp(14px, 1.65cqi, 20px);
  background:
    linear-gradient(
      112deg,
      color-mix(in srgb, var(--paper) 74%, transparent),
      transparent 75%
    ),
    var(--surface);
}
.sticker {
  position: relative;
  display: grid;
  flex: none;
  place-items: center;
  width: clamp(33px, 4.1cqi, 46px);
  aspect-ratio: 1;
  border-radius: 45% 55% 49% 46% / 50% 45% 54% 50%;
  color: var(--metric-ink);
  background: var(--paper);
  box-shadow:
    0 0 0 3px var(--surface),
    0 5px 9px #76344512;
  transform: rotate(-7deg);
  transition: transform 0.35s var(--ease-spring);
}
.sticker svg {
  width: 50%;
  height: 50%;
}
.sticker:before,
.sticker:after {
  content: "";
  position: absolute;
  top: -4px;
  right: 5px;
  width: 14%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: var(--wash);
  box-shadow: 0 0 0 2px var(--surface);
}
.sticker:after {
  top: 8px;
  right: 0px;
  width: 10%;
}
.metric:nth-child(even) .sticker {
  transform: rotate(8deg);
}
.metric:hover .sticker {
  transform: rotate(0deg) scale(1.06);
}
.metric-copy :slotted(small) {
  display: block;
  font-size: 12px;
  font-weight: 450;
  color: var(--muted);
  margin-top: 3px;
}
.metric-copy {
  min-width: 0;
}
.metric-copy h2 {
  font-size: 14px;
  font-weight: 550;
  color: var(--muted);
}
.number {
  font-size: clamp(24px, 2.7cqi, 33px);
  font-weight: 750;
  line-height: 1.35;
  letter-spacing: -0.035em;
}
.number.long {
  font-size: clamp(19px, 2cqi, 27px);
}

.number {
  overflow-wrap: anywhere;
}
.metric.large .sticker {
  display: none;
}
@container (width < 495px) {
  .metric {
    position: relative;
    border-radius: 19px;
    padding: 13px 14px;
  }
  .metric-copy h2 {
    font-size: 13px;
  }
  .sticker {
    position: absolute;
    right: 13px;
    top: 15px;
    width: 30px;
  }
  .metric-copy h2 {
    padding-right: 31px;
  }
  .number {
    margin: 2px 0 4px;
  }
}
@container (width < 333px) {
  .sticker {
    display: none;
  }
  .metric-copy h2 {
    padding: 0;
  }
}
</style>
