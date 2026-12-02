// 11 매치 성사 — 다이얼로그 모양
import { View } from 'react-native';
import { useApp } from '@/state/AppContext';
import { Button, Placeholder, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { goTab } from '@/lib/nav';
import { useDemoFlow } from '@/state/demoFlow';

export default function Match() {
  const { store, update } = useApp();
  const { currentRequest, myBusiness } = useDemoFlow();
  const partner = currentRequest?.businessName ?? store.name;
  const partnerShort = currentRequest ? currentRequest.businessName.slice(0, 2) : store.short;
  const mine = currentRequest ? (myBusiness?.name ?? '내 가게') : '성수 봄빵 베이커리';
  return (
    <View className="flex-1 bg-white">
      <View className="absolute inset-0 bg-black/50" />
      <View className="flex-1 justify-center p-5">
        <View className="min-h-[573px] justify-between gap-5 rounded-[20px] bg-white p-5">
          <View className="items-center gap-5 pt-[60px]">
            <View className="flex-row items-center gap-4">
              <Placeholder label="내 가게" width={84} height={84} round />
              <View className="h-8 w-8 items-center justify-center rounded-full bg-charcoal">
                <Icon name="icon-check-white" />
              </View>
              <Placeholder label={partnerShort} width={84} height={84} round />
            </View>
            <Txt v="h24" className="text-center">
              매치가 성사됐어요
            </Txt>
            <Txt className="text-center">
              {mine} × {partner}
            </Txt>
          </View>
          <Button
            label="협업 바로 가기"
            onPress={() => {
              update({ collabFilter: 'doing' });
              goTab('collab');
            }}
          />
        </View>
      </View>
    </View>
  );
}
