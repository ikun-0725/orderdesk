<script setup>
defineProps({ shape: String })
</script>
<template>
  <svg class="lamp" viewBox="0 0 56 56" fill="none" aria-hidden="true">
    <rect
      x="0"
      y="0"
      width="56"
      height="56"
      rx="7"
      :fill="
        {
          desk: '#eeede8',
          pendant: '#f6eee3',
          wall: '#f2eee4',
          floor: '#e8eae8',
          cloud: '#eceeea',
          reader: '#e1ebe6',
        }[shape]
      "
    />
    <g v-if="shape === 'desk'">
      <ellipse cx="28" cy="46" rx="16" ry="2.3" fill="#d3d1c7" />
      <path d="M26 23h4l2 17 6 3c1 1 0 3-10 3s-11-2-10-3l6-3z" fill="#afa997" />
      <path d="M26 22h2.7v21l-10 .6 6-4z" fill="#faf9f3" />
      <path d="M10 26c1-22 35-22 36 0q-18 5-36 0" fill="#c9c5ba" />
      <path d="M10 26c1-18 23-19 28-10q-13-6-13 11" fill="#fffcf4" />
      <ellipse cx="28" cy="26" rx="18" ry="2" fill="#fff7d7" stroke="#a8a08c" stroke-width=".6" />
    </g>
    <g v-else-if="shape === 'pendant'">
      <path d="M28 0v17" stroke="#585043" stroke-width="1.5" />
      <rect x="23" y="13" width="10" height="9" rx="2" fill="#574132" />
      <path d="M11 37C11 12 45 12 45 37Z" fill="#b56c34" />
      <path d="M11 37c0-16 12-21 20-18q-9 2-9 18" fill="#d9934c" />
      <ellipse cx="28" cy="37" rx="17" ry="3" fill="#7e4822" />
      <ellipse cx="28" cy="37" rx="14" ry="2.5" fill="#ffeac0" />
      <path d="M16 30q1-6 8-8" stroke="#fed299" stroke-width="2" stroke-linecap="round" />
    </g>
    <g v-else-if="shape === 'wall'">
      <ellipse cx="31" cy="29" rx="14" ry="17" fill="#e0d6be" />
      <circle cx="27" cy="27" r="15" fill="#c19c56" />
      <path d="M27 12a15 15 0 0 0 0 30" fill="#a78242" />
      <circle cx="25" cy="27" r="12" fill="#fff9dc" />
      <path d="M14 25q2-9 10-9" stroke="white" stroke-width="2" />
    </g>
    <g v-else-if="shape === 'floor'">
      <ellipse cx="26" cy="49" rx="11" ry="1.8" fill="#bdc1bc" />
      <ellipse cx="25" cy="47" rx="9" ry="1.7" fill="#393d3e" />
      <path d="M25 47V16l8-6" stroke="#252d30" stroke-width="1.6" />
      <path d="M31 7h9l4 12H27z" fill="#313639" />
      <path d="M31 7h4l-2 12h-6z" fill="#525959" />
      <ellipse cx="35.5" cy="19" rx="8.5" ry="1" fill="#faf1da" />
    </g>
    <g v-else-if="shape === 'cloud'">
      <path d="M28 0v27" stroke="#545247" />
      <ellipse cx="28" cy="28" rx="20" ry="11" fill="#d1cebd" />
      <ellipse cx="28" cy="26" rx="19" ry="9" fill="#fffbee" />
    </g>
    <g v-else>
      <path d="M24 44L13 24l18-10" stroke="#335648" stroke-width="2" />
      <path d="M16 43h18l2 4H14zm11-31 8-4 10 12-16 7z" fill="#316348" />
      <circle cx="13" cy="24" r="3" fill="#558065" />
    </g>
  </svg>
</template>
