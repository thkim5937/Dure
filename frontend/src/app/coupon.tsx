// 13 협업 쿠폰 QR
import { Image, View } from 'react-native';
import { router } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { Button, CtaBar, InfoRow, Screen, Txt } from '@/components/ui';

export default function Coupon() {
  const { state, update, toast } = useApp();
  const next = () => {
    // TODO: 쿠폰 발급 API
    if (!state.couponIssued) {
      update({ couponIssued: true });
      toast('쿠폰을 발행했어요');
    }
    update({ captionIdx: 0 });
    router.push('/content');
  };
  return (
    <Screen title="협업 쿠폰" gap={20} footer={<CtaBar primary={{ label: '홍보물 만들러 가기', onPress: next }} />}>
      <View className="gap-2.5 rounded-xl border border-outline bg-white p-5">
        <Txt v="bold">봄 협업 세트 10% 할인</Txt>
        <InfoRow label="유효 기간" value="4월 1일 ~ 4월 30일" />
        <InfoRow label="사용처" value="두 가게 모두" />
        {/* TODO: 지금은 고정 샘플 QR이에요. 쿠폰 발급 API가 생기면 실제 코드로 QR을 그려요. */}
        <View className="h-[150px] w-[153px] self-center overflow-hidden rounded-lg border border-outline">
          <Image
            source={require('../../assets/images/coupon-qr.png')}
            style={{ width: '100%', height: '100%' }}
            resizeMode="contain"
            accessibilityLabel="QR 코드"
          />
        </View>
        <Txt tone="sub" className="text-center">
          쿠폰 코드 BOM2026
        </Txt>
      </View>
      <Button
        label="쿠폰 이미지 저장"
        variant="secondary"
        onPress={() => toast('쿠폰 이미지를 저장했어요')}
      />
    </Screen>
  );
}
