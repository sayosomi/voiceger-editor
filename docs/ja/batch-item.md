# BATCH ITEM

`BATCH ITEM` は、`BATCH LIST` に登録した Caption を1件ずつ開き、文章・発音・セクション・Takeを操作する画面です。

Captionの登録と一括生成は [BATCH LIST](batch-list.md)、Takeの生成・再生・採用の基本操作は [はじめての音声生成](tui.md) を参照してください。

## 画面の見方

今回は、次の3件のCaptionがBATCH LISTに登録されている状態を例にします。

```text
おはようなのだ。
今日はずんだ餅を食べるのだ。
また明日なのだ。
```

3番目の「また明日なのだ。」を開き、Takeを2本生成した画面です。

![Takeを2本生成したBATCH ITEM](images/batch-item/01-batch-item-takes.png)

| 項目 | 内容 |
|---|---|
| `< 3 / 3 >` | 現在開いているCaptionの位置 |
| `[S] Style` | このCaptionの音声生成に使用するスタイル |
| `[V] Speed` | このCaptionの音声生成に使用する話速 |
| `[E] Caption` | ファイル名やTXT出力に使う文章 |
| `[B] Build pronunciation` | Captionから発音情報を再作成 |
| `JA` / `EN` | 実際に読み上げる日本語・英語の発音情報 |
| `[P] Preview` | 現在の発音情報で全文を試聴 |
| `[A] Add section` | 読み上げるセクションを追加 |
| `Candidates` | 生成したTakeと、それぞれの生成条件 |
| `[G] Generate` | Takeを生成・再生成 |

Up / Downで項目を移動できます。Tab / Shift+Tabでは主要な項目間を移動できます。

## Caption間を移動する

`BATCH ITEM` を開いたまま、`[` で前、`]` で次のCaptionへ移動できます。

タイトル行の位置表示にフォーカスを合わせた場合は、Left / Rightでも移動できます。先頭と末尾でループはしません。

Escで`BATCH LIST`に戻ります。

## StyleとSpeedを変更する

`BATCH ITEM` では、Captionごとに音声のStyleとSpeedを設定できます。

```text
[S] Style     < Neutral >
[V] Speed     < 1.00x >
```

`S` を押すとStyle、`V` を押すとSpeedにフォーカスが移動します。

フォーカスした項目は、Left / Rightキーで変更できます。

Styleは選択できるスタイルを順番に切り替えます。最後のスタイルからRightを押すと最初に戻り、最初のスタイルからLeftを押すと最後に移動します。

Speedは0.01刻みで変更できます。Enterを押して数値を直接入力することもできます。入力をキャンセルする場合はEscを押してください。

変更したStyleとSpeedは、現在開いているCaptionにだけ適用されます。ほかのCaptionや共通のSettingsには影響しません。

### 生成済みのTakeについて

**StyleやSpeedを変更しても、生成済みのTakeは削除されません。採用状態も維持されます。**

画面上部のStyleとSpeedは、これから生成するTakeに使用される設定です。

一方、`Candidates` には、各Takeを生成したときのStyle・Speed・音声の長さが表示されます。

```text
Candidates
  [1] ✓ Take 1  Neutral | 1.00x | 2.15s
  [2]   Take 2  Sweet   | 1.10x | 2.04s
```

この例では、Take 1をNeutral・1.00xで生成した後、StyleとSpeedを変更してTake 2を生成しています。

設定を変更しても、すでに生成したTakeの音声や生成条件は変わりません。

新しい設定を反映した音声が必要な場合は、Takeを再生成してください。

## Captionの文章を編集する

`[E] Caption` では、登録済みのCaptionの文章を変更できます。

今回は2番目のCaptionを次のように変更します。

変更前：

```text
今日はずんだ餅を食べるのだ。
```

変更後：

```text
今日はずんだ餅をたくさん食べるのだ。
```

1. `BATCH ITEM 2/3` で`E`を押し、`EDIT CAPTION TEXT`を開きます。
2. 文章を変更し、Enterで編集を終了します。
3. `[A] Apply` を実行します。

![変更後の文章を表示したEDIT CAPTION TEXT](images/batch-item/02-edit-caption.png)

`[C] Clear` は編集中の文章を空にし、`[R] Reset` は編集開始時の文章に戻します。Escでは変更を破棄します。

**Captionを変更しても、既存の発音情報やTakeはクリアされません。**

Captionはファイル名やTXT出力に使用する情報として、実際の読み上げ内容とは独立して編集できます。

Caption変更に合わせて読み上げ内容も変更したい場合は、該当するセクションの文章を編集するか、`[B] Build pronunciation` でCaptionから発音情報を再作成してください。

## 読み上げ内容をまとめて試聴する

`BATCH ITEM` で `p` を押すか、最後の発音行の下にある `[P] Preview` を選んでEnterを押します。このCaptionのStyle・Speedとサンプリング設定を使い、変更を反映済みの全セクションを順番に読み上げます。

Captionだけを編集した場合も、現在の発音情報を使います。試聴してもTakeは増えず、候補、採用状態、保存済みファイルはそのままです。

## セクションを追加する

`[A] Add section` では、日本語または英語のセクションを読み上げ内容の末尾に追加できます。

ここでは、2番目のCaptionに英語の `Very sweet!` を追加します。以下の追加例は、先ほどのCaption編集例とは独立した操作例です。

1. `BATCH ITEM` で`A`を押し、`ADD SECTION`を開きます。
2. `Text` に `Very sweet!` を入力し、Enterで編集を終了します。
3. `Language` にフォーカスを合わせ、Left / Rightで `English` を選択します。
4. `[A] Add` を実行します。

![EnglishでVery sweet!を追加するADD SECTION](images/batch-item/03-add-section.png)

成功すると、元の日本語セクションの後に英語の発音情報が表示されます。

![日本語セクションと英語セクションが共存するBATCH ITEM](images/batch-item/04-mixed-sections.png)

この画面では、`JA` に日本語のアクセント、`EN` に `Very` と `sweet` のARPAbetが表示されています。英語の発音は追加時に自動作成され、あとから編集できます。

**セクションを追加すると、既存のTakeはクリアされます。** 読み上げる内容が変わったため、必要に応じて再生成してください。

### セクションを削除する

日本語・英語のどちらも、発音行を選択してEnterで`EDIT PRONUNCIATION`を開き、`[X] Delete section`から削除できます。

削除前には`DELETE SECTION?`が表示され、対象セクションの全文を確認できます。`[D] Delete`で確定、Escでキャンセルします。削除対象は選択したアクセント句・単語だけではなく、**そのセクション全体**です。

最後の1セクションは削除できません。削除するとCaptionは維持されますが、既存のTakeはクリアされます。

## セクションとCaptionの違い

Captionとセクションには、別々の文章を設定できます。

これは、動画編集で**字幕と音声の内容を変えたい場合**などに便利です。例えば、キャラクターが本心とは違うことを話している場面を考えます。

**字幕（Caption）**

```text
だいすきなのだ！
```

**実際に読み上げる文章（日本語セクション）**

```text
別にお前のことなんか全然好きじゃないのだ！
```

このような場合は、Captionに「だいすきなのだ！」を設定し、日本語の発音行から`[E] Edit text`を開いて、実際に読み上げる文章を変更します。

![実際に読み上げる文章を編集するEDIT SECTION TEXT](images/batch-item/05-edit-section-text.png)

変更をApplyした後の`BATCH ITEM`では、Captionは「だいすきなのだ！」のまま、発音情報は別のセリフに対応する内容になっています。

![字幕用のCaptionと異なるセリフの発音情報](images/batch-item/06-caption-vs-utterance.png)

`[A] Add section` は新しい読み上げ内容を末尾に追加する操作です。既存セクションの文章を置き換えたい場合は、`Edit text` を使用してください。

### 出力されるTXTとファイル名

TXT出力を有効にしてTakeを採用すると、音声ファイルと一緒に、**Captionと同じ内容のTXTファイル**が保存されます。

上の例で出力されるTXTの内容は次のとおりです。

```text
だいすきなのだ！
```

音声では別のセリフを読み上げても、ファイル名とTXTには**採用時点のCaption**が使用されます。

![Take採用後のBATCH ITEMと保存されたMP3・TXT・LABのファイル名](images/batch-item/07-accepted-output.png)

この画像ではTake 2が採用され、画面下部のStatusにMP3・TXT・LABの保存ファイル名が表示されています。出力される形式と追加ファイルは設定によって異なります。

このように、**Captionを字幕用、セクションを音声用として使い分けることができます。**

## 発音情報を再作成する

`[B] Build pronunciation` では、現在のCaptionから発音情報を作り直せます。

別のCaptionで音声を生成している間も、発音情報のないCaptionを開くと自動で発音情報を作成します。`B` での再作成もできます。一括生成では、処理が終わったCaptionと一括生成の対象外のCaptionで利用できます。

Takeの保存中は、保存が終わってから発音情報を作成してください。英語の発音処理では、Voicegerが処理中のTakeの生成が終わるまで待つことがあります。

**日本語と英語の自動判定**

Captionから発音情報を作成するとき、日本語と英語の部分は自動的に判定されます。

例えば「今日はOpenAIを使うのだ！」では、日本語・英語・日本語の3つのセクションに分かれます。

漢字は日本語として扱われるため、「三、二、一！」のような文章も日本語として処理されます。数字や句読点も、文章から欠落しないように扱われます。

自動判定されたセクションは、あとから文章や発音を編集できます。

Captionを編集しただけでは、読み上げる文章や発音情報は自動的に変わりません。Captionの変更を読み上げにも反映したい場合に、`Build pronunciation`を実行します。

手動で調整した発音情報や追加したセクションがある場合は、再作成によって上書きされます。必要に応じて確認画面が表示されます。

**発音情報を再作成すると、既存のTakeと採用状態はクリアされます。** 一部の読みやアクセントだけを直したい場合は、該当する発音行を編集してください。

## Takeを再生成する

生成済みのTakeは、未採用のものを1本だけ、またはまとめて再生成できます。

### 1本だけ再生成する

今回は、2本あるTakeのうちTake 2だけを再生成します。

1. `Candidates` からTake 2にフォーカスを合わせます。
2. `r`を押します。
3. 再生成の完了を待ちます。

![Take 2だけを再生成したBATCH ITEM](images/batch-item/08-regenerate-one.png)

撮影例ではTake 1が **3.86秒のまま**、Take 2が **4.30秒から4.50秒** に変わっています。Take 1は維持され、Take 2だけが置き換わりました。

Takeを再生成すると、現在のStyleとSpeedが使用されます。

例えば、Take 1をNeutral・1.00xで生成した後、StyleをSweet、Speedを1.10xに変更してTake 2だけを再生成すると、Take 1はそのまま残り、Take 2だけが新しい設定の音声に置き換わります。

採用済みのTakeは再生成できません。採用済みTakeにフォーカスして `r` を押すと、Statusに理由が表示されます。音声と採用状態は変わりません。

すでにOutputへ保存したファイルは、再生成しても削除されません。

### 未採用のTakeをまとめて再生成する

生成済みのTakeがある場合、`[G] Generate` は `[G] Regenerate all` に変わります。採用済みのTakeがある場合は `[G] Regenerate unaccepted` と表示されます。

`[G]` を実行すると、未採用のTakeだけを再生成します。採用済みTakeの音声・生成時のStyleとSpeed・採用状態は維持されます。再生成するTakeが残っていない場合は、処理を開始せずStatusで通知します。

`[G]` の行にフォーカスを合わせ、Left / Rightで次回生成するTake数を変更できます。採用済みTakeが失われるTake数への削減はできません。

Take数だけを変更しても、その時点では既存の候補は削除されません。

## Takeを整理する

### すべての候補を削除する

`[C] Clear candidates` は、現在のCaptionの生成済み候補をすべて削除する操作です。

`C`を押すと確認画面が表示されます。

![CLEAR CANDIDATESの確認画面](images/batch-item/09-clear-candidates.png)

`[C] Clear candidates`で削除を確定し、Escでキャンセルできます。削除すると候補と採用状態がクリアされますが、**すでにOutputへ保存した音声・TXTなどのファイルは削除されません**。

### Takeがクリアされる操作

| 操作 | 既存のTake |
|---|---|
| Captionの文章を変更 | 維持 |
| セクションの文章を変更 | クリア |
| 発音・アクセントを変更 | クリア |
| `Add section` / `Delete section` | クリア |
| `Build pronunciation` | クリア |
| BATCH ITEMでStyle・Speedを変更 | 維持 |
| 共通SettingsでStyle・Speed・サンプリング値を変更 | 維持（以降の生成・再生成に新設定を使用） |
| Take数のみを変更 | 維持 |

Takeの再生・採用の基本操作は [はじめての音声生成](tui.md) を参照してください。

## Captionを削除する

`[X] Delete caption` は、現在のCaptionを`BATCH LIST`から削除する操作です。

`X`を押すと、削除対象と注意事項を表示した確認画面が開きます。

![DELETE CAPTIONの確認画面](images/batch-item/10-delete-caption.png)

`[D] Delete caption`で確定すると、そのCaptionと一時的なTakeが削除され、`BATCH LIST`に戻ります。

Escでキャンセルした場合、CaptionとTakeは維持されます。すでにOutputへ保存したファイルは削除されません。

## その他の操作

| キー | 操作 |
|---|---|
| `1`〜`9` | 対応するTakeへ移動して再生 |
| `0` | Takeが10本以上ある場合に番号を指定 |
| Space | 選択中のTakeを再生 |
| 右矢印 | 候補一覧で選択中の未採用Takeを非表示にして次へ |
| 左矢印 / `U` | 候補一覧・末尾・待機行で直前の非表示を元に戻して再生 |
| `S` | Styleに移動 |
| `V` | Speedに移動 |
| `D` | Dictionaryを開く |
| `?` | Helpを開く |
| Esc | BATCH LISTに戻る |

同じCaptionで音声を生成している間も、完成したTakeを選んでEnterを押すと採用・保存できます。個別生成・一括生成とも、Caption全体の生成終了を待つ必要はありません。再生成予定・再生成中のTakeは新しい音声が完成するまで操作できません。保存中のTakeは非表示や再生成の対象外です。

音声生成と保存はそれぞれ同時に1件まで実行できます。保存先や音声形式などの設定は [設定](settings.md) を参照してください。

## 関連ドキュメント

- [はじめての音声生成](tui.md) — Takeの生成・再生・採用
- [BATCH LIST](batch-list.md) — 複数Captionの管理と一括生成
- [日本語の発音編集](japanese-pronunciation.md) — 読みとアクセントの編集
- [英語の発音編集（ARPAbet）](arpabet.md) — 音素と強勢の編集
- [設定](settings.md) — 音声生成設定と保存先
