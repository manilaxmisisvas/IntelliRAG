export function Hero() {
  return (
    <svg className="hero" viewBox="0 0 260 144" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="sheet" x2=".6" y2="1">
          <stop stopColor="#fff" />
          <stop offset="1" stopColor="#ebe6ff" />
        </linearGradient>
        <linearGradient id="violet" x2=".8" y2="1">
          <stop stopColor="#baaaff" />
          <stop offset=".5" stopColor="#9271ff" />
          <stop offset="1" stopColor="#5935da" />
        </linearGradient>
        <linearGradient id="edge" x2="1" y2="1">
          <stop stopColor="#efeaff" />
          <stop offset="1" stopColor="#9578ff" />
        </linearGradient>
        <filter id="blur" x="-50%" y="-100%" width="200%" height="300%">
          <feGaussianBlur stdDeviation="5" />
        </filter>
        <path id="star" d="M0 -10Q1 -1 9 0Q1 1 0 10Q-1 1 -9 0Q-1 -1 0 -10Z" />
      </defs>
      <ellipse
        cx="131"
        cy="130"
        rx="55"
        ry="4"
        fill="#8b61ff"
        opacity=".2"
        filter="url(#blur)"
      />
      <path
        d="M87 88C-18 142 51 15 63 55S-28 68 19 41M158 77C232 26 236 107 209 91S233 51 255 73"
        stroke="#a28de8"
        strokeDasharray="3 4"
        strokeLinecap="round"
        opacity=".7"
      />
      <g transform="rotate(-15 123 74)">
        <rect
          x="77"
          y="33"
          width="77"
          height="86"
          rx="10"
          fill="url(#edge)"
          stroke="#aa92ff"
        />
        <rect
          x="79"
          y="31"
          width="74"
          height="86"
          rx="9"
          fill="url(#sheet)"
          stroke="#beafff"
        />
      </g>
      <g transform="rotate(11 137 74)">
        <rect
          x="106"
          y="20"
          width="74"
          height="94"
          rx="10"
          fill="url(#violet)"
          stroke="#9371f7"
        />
        <rect
          x="104"
          y="17"
          width="74"
          height="94"
          rx="10"
          fill="url(#sheet)"
          stroke="#baacfc"
        />
        <path
          d="M118 34h42m-42 10h29"
          stroke="#cec1ff"
          strokeWidth="4"
          strokeLinecap="round"
        />
      </g>
      <g transform="rotate(-5 127 76)">
        <path
          d="M86 35q0-10 10-10h43l22 22v61q0 10-10 10H96q-10 0-10-10Z"
          fill="url(#sheet)"
          stroke="#b4a0fa"
          strokeWidth="1.5"
        />
        <path d="M139 25v14q0 8 8 8h14" fill="url(#edge)" stroke="#b29dfa" />
        <rect x="99" y="41" width="27" height="6" rx="3" fill="#9472fd" />
        <path
          d="M101 60h44m-44 11h32m-32 11h23m-23 11h17"
          stroke="#c8b8ff"
          strokeWidth="4"
          strokeLinecap="round"
        />
      </g>
      <g transform="rotate(7 160 90)">
        <rect x="127" y="60" width="61" height="62" rx="17" fill="#5031c0" />
        <rect
          x="127"
          y="57"
          width="61"
          height="62"
          rx="17"
          fill="url(#violet)"
          stroke="#cabdff"
          strokeWidth="1.5"
        />
        <use
          href="#star"
          transform="translate(155 89) scale(1.95)"
          fill="white"
        />
        <use
          href="#star"
          transform="translate(170 74) scale(.76)"
          fill="white"
        />
      </g>
      <g fill="#997cf9">
        <use href="#star" transform="translate(67 23) scale(.88)" />
        <use href="#star" transform="translate(200 39) scale(.7)" />
        <use href="#star" transform="translate(60 109) scale(.55)" />
        <circle cx="50" cy="34" r="2" />
        <circle cx="215" cy="110" r="2.5" />
        <circle cx="202" cy="19" r="2" />
      </g>
    </svg>
  );
}
