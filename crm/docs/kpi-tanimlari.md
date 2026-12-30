# Hirelign • Gösterge sözlüğü

Zamanlar Türkiye saatinde ve seçili tarihler dahil hesaplanır. Başarılı analiz, hl_activities içinde k=analysis ve ok=true olan tek olaydır. Kayıt türü filtresi tüm adaylara, edinim kanalı filtresi dönem raporlarına uygulanır. Boş payda için oran yerine çizgi gösterilir. Önceki dönem aynı uzunlukta, bitişik aralıktır.

| Gösterge | Tanım |
|---|---|
| Başarılı analiz | Seçili dönem içindeki başarılı analiz sayısı |
| Aktif aday | En az bir başarılı analiz yapan farklı aday sayısı |
| İlk sonucu alan | Saklı ilk başarılı analiz tarihi dönemde olan aday sayısı |
| Analiz / aktif aday | Başarılı analiz sayısı ÷ aktif aday |
| Tekrar oranı | Dönemde en az iki başarılı analizi olan aday ÷ aktif aday |
| Başarı oranı | Başarılı analiz ÷ tüm analiz denemeleri |
| Açık talep | Dönemde oluşturulan, bugün Yeni veya İnceleniyor durumunda olan destek ve iletişim kayıtları |
| Ortalama çözüm | Dönemde açılan, dönem sonuna kadar çözülen taleplerde resolved − t ortalaması |
| Zamanında ilk yanıt | Hedef saat içinde işlem görenler ÷ ilk yanıtı kaydedilenler |
| Zamanında çözüm | Süresinde çözülenler ÷ çözüm zamanı kaydedilenler |
| CV talepleri | Açılış tarihi dönemde olan başvuruların güncel durum dağılımı |
| Aktivasyon | Yedi günü tamamlayan yeni hesaplar içinde ilk yedi günde deneme, sonuç, ikinci sonuç sayı ve payları |
| M0 ve sonraki aylar | İlk başarılı analiz ayına göre hesaplar ve sonraki takvim aylarında yeniden başarılı olanların başlangıç grubuna oranı |
| Kariyer kapsamı | Son 60 takvim gününde beyanı olan açık hesaplar ÷ açık hesaplar |
| İş buldum payı | Son güncel beyanı İş buldum olanlar ÷ güncel beyanı olanlar |
| Beceri açığı | Bir terimin eksik işaretlendiği analizler ÷ terimin arandığı başarılı analizler |
| Kampanya dönüşümü | Son uygun tıklamadan itibaren 30 gün içinde analiz yapan tekil adaylar ÷ ulaşılan tekil adaylar. Yalnızca sentetik geçmiş |
| Özellik kullanımı | İşlem türüne göre başarılı işlemi olan tekil adaylar |

Acil, normal ve düşük öncelikte ilk yanıt hedefi 2, 8, 24 saat, çözüm hedefi 8, 24, 72 saattir. İlk yanıt, durum değişikliğinin kaydedildiği andır. Adayın gerçekten mesaj okuduğu anlamına gelmez.

Yaşam döngüsü son 90 günlük kayıtları inceler. 30 günden uzun süredir sonuç almayan kullanıcı pasifleşebilir. Bunun istihdam sonucu bilinmez. R/F haritasında R için 0–3, 4–7, 8–14, 15–30 ve 31+ gün, F için 1, 2, 3, 4 ve 5+ işlem kullanılır. İstihdam ve ara verme beyanları kampanyaları yeni beyana kadar durdurur. Eşikler proje varsayımıdır. 60 günlük süre geçince kariyer durumu bilinmiyor olur. Başvuru kayıtları otomatik olarak analiz veya istihdam sayılmaz.

Yöntem kaynakları ve uyarlama sınırları CRM’de Yöntem ve ayarlar ekranındadır. Beceri terimleri adayın gerçek beceri düzeyinin, iş bulma beyanları Hirelign’ın nedensel katkısının kanıtı değildir.
## v6 • Eklenti ölçümleri

Otomatik tarama, trigger=automatic olaylarının sayısıdır. Bu olaylar diğer KPI’lardan ve kampanya segmentlerinden çıkarılır. Ortalama uyum, başarılı ve manuel analizlerdeki sayısal skorların toplamının puanlı analiz adedine bölümüdür. Sıfır geçerlidir. Puan yoksa çizgi gösterilir. Hedef pozisyon analizden alınır, eksikse beceri filtresinde profil mesleğine dönülür. Olay kaynağı ile adayın edinim kanalı farklı alanlardır.
