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
        accent: '#FFFD9F', // 강조(노랑)
        mid: '#BFB7AE', // 중간 톤
        'brand-soft': '#F4F1EE', // 파란 배경 위 보조 글자
      },
    },
  },
  plugins: [],
};
