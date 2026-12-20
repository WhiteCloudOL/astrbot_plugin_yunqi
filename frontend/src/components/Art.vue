<script setup lang="ts">
import cup from "../cup.svg";
defineProps<{ title?: string }>();
</script>
<template>
  <img
    v-if="title && /陶艺|杯|陶瓷|釉|出窑/.test(title)"
    class="illustration"
    :src="cup"
    alt=""
    aria-hidden="true"
  />
  <svg
    v-else
    class="illustration"
    viewBox="0 0 336 230"
    fill="none"
    aria-hidden="true"
  >
    <defs>
      <linearGradient id="cover" x1="30%" y1="0" x2="65%" y2="100%">
        <stop stop-color="#a0c5ff" />
        <stop offset="1" stop-color="#7598e5" />
      </linearGradient>
      <linearGradient id="sheet" x1="0" x2="90%" y1="0" y2="100%">
        <stop stop-color="#fff" />
        <stop offset="1" stop-color="#ffefd2" />
      </linearGradient>
    </defs>
    <path
      fill="#fff"
      opacity=".49"
      d="M28 168c-3-42 42-76 82-71 13-68 104-94 154-40 17 19 15 35 12 49 40 5 58 49 21 72-31 20-231 27-257 14-8-4-12-13-12-24Z"
    />
    <circle cx="232" cy="78" r="53" fill="#fff4d8" />
    <ellipse cx="162" cy="196" rx="132" ry="13" fill="#7581cc" opacity=".21" />
    <path
      d="M57 166C8 125 61 45 148 70s177 73 171 2"
      stroke="#fff"
      stroke-width="2.4"
      stroke-dasharray="5 5"
    />
    <g fill="#8b9fe5">
      <path
        d="M66 178q-25-42-30-78 17 47 33 74M52 145q-10-23-36-24 3 18 36 24m-9-25q-17-18-9-37 13 12 9 37m14 36q-7-25 9-36 6 21-9 36"
      />
      <path
        d="M272 170q20-21 25-45-4 30-25 50m18-29q9-21 27-21-7 17-27 21m-6 16q18-13 30-3-8 10-30 3m6-22q-14-9-9-26 13 10 9 26"
      />
    </g>
    <g
      stroke-linejoin="round"
      stroke="#44578e"
      stroke-width="3"
      stroke-linecap="round"
    >
      <path
        d="m65 163 69-42 122 22 11 25-88 32-118-24q-5-6 4-13Z"
        fill="url(#cover)"
      />
      <path
        d="m66 155 78-31 118 20-4 20-82 29-108-21q-6-4-2-17Z"
        fill="#fff9ee"
      />
      <path d="m69 164 106 22 80-28" stroke="#c4cce5" stroke-width="2" />
      <path d="m67 155 81-34 114 23-87 33Z" fill="#f2f4ff" />
      <path
        d="M74 150q20-55 21-80l80 15 0 92q-28-22-101-27Z"
        fill="url(#sheet)"
      />
      <path
        d="M175 177q6-54 0-92 44-31 93-26l-12 82q-47 4-81 36Z"
        fill="url(#sheet)"
      />
      <path
        d="m108 94 48 9m-51 5 51 10m-54 3 36 8m57-10 34-14m-36 28 42-16"
        stroke="#b2bfeb"
        stroke-width="4"
      />
      <path
        d="m207 154 4 25 8-9 11 2-4-27"
        fill="#ffab91"
        stroke="#b26b65"
        stroke-width="2"
      />
      <path
        d="m188 120 4-25 55-70q4-4 8-1l9 7q4 3 0 9l-56 70Z"
        fill="#ffc36e"
      />
      <path d="m192 95 16 15-20 10Z" fill="#ffefcf" />
      <path d="m189 118 2-9 6 6Z" fill="#435382" />
      <path d="m239 36 16 14" stroke-width="6" stroke="#fff" />
      <path d="m210 87 25-33" stroke="#fff3ca" stroke-width="4" />
      <path
        d="M74 78a13 13 0 0 1 1-26 20 20 0 0 1 39 2 12 12 0 0 1 0 24Z"
        fill="white"
        stroke="#7188d7"
      />
      <path d="M84 63q3 5 5 0m12 0q3 5 5 0m-14 5q4 4 7 0" stroke-width="2.3" />
    </g>
    <g fill="#ffb252">
      <path
        d="M41 30q1 12 11 13-10 1-11 13-2-12-12-13 11-1 12-13m250 38q2 14 13 15-12 1-13 15-2-14-14-15 13-2 14-15M49 168q1 9 8 10-7 0-8 10-1-10-8-10 8-1 8-10"
      />
      <circle cx="206" cy="35" r="4" />
    </g>
    <path fill="white" d="m146 26 3 8 7 2-7 2-3 9-2-9-8-2 8-2Z" />
  </svg>
</template>
