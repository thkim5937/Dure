/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./src/**/*.{ts,tsx}'],
    presets: [require('nativewind/preset')],
  darkMode: 'class',
  theme: {
    extend: {
      
      colors: {
        ink: '#47423E', // 기본 글자
        sub: '#6F6862', // 보조 글자
        line: '#DCD5CD', // 카드·입력칸 테두리
        hair: '#E8E3DD', // 구분선
        fill: '#F4F1EE', // 사진 자리, 안내 박스
        brand: '#47423E', // 주요 버튼, 선택 상태
        accent: '#FFF5CE', // 강조(노랑)
        mid: '#A39B92', // 중간 톤
        'brand-soft': '#F4F1EE', // 파란 배경 위 보조 글자
        // Figma 변수 이름 그대로 (live Figma 파일 기준)
        charcoal: '#47423E',
        'charcoal-pressed': '#2A2623',
        sand: '#DCD5CD',
        cream: '#F4F1EE',
        yellow: '#FFF5CE',
        'text-sub': '#6F6862',
        'brand-line': '#E8E3DD',
        outline: '#BFBFBF', // 입력칸·검색 테두리
        divider: '#E0E0E0', // 헤더 아래 선
      },
    },
  },
  plugins: [],
};
