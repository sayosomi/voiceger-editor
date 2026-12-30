# はじめての音声生成

Voiceger Editor で Caption を追加し、発音を調整して、Take を生成・保存するまでの基本操作です。

Voiceger Editor では、音声にする文章を **Caption**、Caption から生成した候補音声を **Take** と呼びます。

## 1. 起動

Voiceger の Python 環境を有効にして、Voiceger Editor を起動します。

```bash
voiceger-editor
```

起動すると `BATCH LIST` 画面が表示されます。

![起動直後の BATCH LIST](images/tui/01-batch-list-empty.png)

## 2. Caption を追加

`[A] Add captions` を開き、次の文章を入力します。

```text
東北ずん子
```

Enter で入力を終了し、`[A] Apply` を実行します。

`BATCH LIST` に Caption が追加されます。

![東北ずん子を追加した BATCH LIST](images/tui/02-batch-list-caption.png)

追加した Caption を選択して Enter を押すと、`BATCH ITEM` が開きます。

## 3. アクセント位置を変更

Caption を開くと、発音情報が自動的に作成されます。

「東北ずん子」の自動変換結果は次のとおりです。

```text
▶ JA | ト ー ホ ク ズ ン [コ]
```

![アクセント変更前の BATCH ITEM](images/tui/03-accent-before.png)

`[]` で囲まれたモーラがアクセント位置です。

発音行にフォーカスを合わせて Left キーを2回押し、アクセント位置を「コ」から「ズ」に移動します。

```text
▶ JA | ト ー ホ ク [ズ] ン コ
```

![アクセント変更後の BATCH ITEM](images/tui/04-accent-after.png)

Left / Right キーで、アクセント位置を1モーラずつ移動できます。

## 4. アクセント句の区切りを変更

Esc で `BATCH LIST` に戻り、次の Caption を追加します。

```text
四国めたんは没落令嬢なのだ
```

追加した Caption を開き、日本語の発音行を選択して Enter を押します。

`EDIT PRONUNCIATION` が開きます。

![変更前の EDIT PRONUNCIATION](images/tui/05-pronunciation-before.png)

自動変換された発音は次のとおりです。

```text
シコクメ' タ'ンワ ボツラクレ'ージョーナ ノダ'
```

スペースはアクセント句の区切り、`'` はアクセント位置を表します。

次のように編集します。

```text
シ'コク メ'タンワ ボツラクレ'ージョー ナノダ'
```

![変更後の EDIT PRONUNCIATION](images/tui/06-pronunciation-after.png)

Enter で編集を終了し、`[A] Apply` を実行します。

`BATCH ITEM` の表示が次のように変わります。

```text
JA | [シ] コ ク
   | [メ] タ ン ワ
   | ボ ツ ラ ク [レ] ー ジョ ー
   | ナ ノ [ダ]
```

![アクセント句の区切り変更後の BATCH ITEM](images/tui/07-phrase-after.png)

読みやアクセントの修正、発音表記のルールについては、[日本語の発音編集](japanese-pronunciation.md)を参照してください。

## 5. Take を生成

`[G] Generate` を実行します。

初期設定では4 Takeを生成します。

生成中も、完成した Take から順に `Candidates` に表示されます。

![4 Take生成後の BATCH ITEM](images/tui/08-takes-generated.png)

生成済みのTakeがある場合、`[G] Generate` は `[G] Regenerate all` に変わります。

採用済みのTakeがある場合は、`[G] Regenerate unaccepted` と表示されます。この操作では未採用のTakeだけを再生成し、採用済みのTakeは変更されません。

すべてのTakeが採用済みの場合は、再生成を開始しません。

各Takeには、生成時のStyle・Speed・音声の長さが表示されます。

StyleやSpeedを変えてTakeを生成・再生成する方法は、[BATCH ITEM](batch-item.md)を参照してください。

## 6. Take を再生

Up / Down で Take にフォーカスを移動すると、その Take が再生されます。

Space でフォーカス中の Take を再生できます。

`1`〜`9` の数字キー、または `0` → 番号入力 → Enter で、元の番号の Take に直接移動して再生できます。

- 右矢印で採用前の Take を非表示にし、次の表示中の Take を直ちに再生します。
- 上下矢印では候補を残したまま、表示中の Take を順に聴けます。
- 候補の最後で止まったときは Home で先頭から聴き直せます。
- 候補一覧・末尾・待機行で左矢印（または `U`）を押すと、直前に非表示にした Take を元の位置に戻して再生します。繰り返し元に戻すこともできます。
- `T` で非表示の Take を聴き直せます。Enter で選んだ Take を戻し、Esc で候補一覧に戻ります。

候補番号は欠番を含めて変わりません。非表示の番号には通常の番号指定では移動できません。
すべて非表示にしても Undo や Hidden から戻せます。採用済みの Take は非表示にできません。
非表示の状態は Caption ごとに一時的に保持され、音声ファイルの保存や削除は行いません。
候補のクリア・無効化で履歴も消え、再生成された Take は表示されます。
`Candidates (N)` は生成済みで表示中の候補数です。非表示の候補があるときだけ `[T] Hidden (N)` が表示されます。ショートカットの一覧は `?` で確認できます。

個別生成・一括生成のどちらでも、現在生成中の Caption の完成した Take から聴き比べや非表示の操作ができます。再生成予定・再生成中の Take は、新しい音声が完成してから確認できます。
右矢印・下矢印で次の Take を聴こうとしたとき、まだ生成中なら `Waiting for Take N…` の行にフォーカスが移動します。そこに留まっていれば完成時に一度だけ自動で再生されます。別の候補への移動、Hidden の表示、番号入力などを始めると自動再生は解除され、新しい候補が追加されても今の操作を妨げません。

## 7. Take を採用

採用する Take にフォーカスを合わせて Enter を押します。

保存に成功した Take には `✓` が表示されます。

![Take採用後の BATCH ITEM](images/tui/09-take-accepted.png)

採用した音声は、現在の Output フォルダに保存されます。

このスクリーンショットでは、Take 1を採用してWAVファイルを保存しています。保存形式や追加ファイルは設定によって異なります。

保存先や音声形式については [設定](settings.md) を参照してください。

Take を採用しても、ほかの候補は残ります。

同じ Caption が生成中でも、完成した Take は採用・保存できます。保存中も生成は続き、ほかの完成した Take の確認もできます。保存処理中の Take 自体は非表示・再生成できません。保存に失敗した場合は Enter で再試行できます。生成をキャンセルしても保存済みの音声は残ります。

同じCaptionで複数のTakeを採用できます。別のTakeに移動してEnterを押すと、そのTakeも保存・採用されます。採用済みのTakeにもう一度Enterを押しても、ファイルは重複保存されません。

## 8. BATCH LIST に戻る

Esc で `BATCH LIST` に戻ります。

Takeを1本採用したCaptionには `[✓]`、2本なら `[✓2]`、3本なら `[✓3]` と表示されます。

![Take採用後の BATCH LIST](images/tui/10-batch-list-accepted.png)

画面上部の `Accepted 1/2` は、Takeの本数ではなく、採用済みTakeがあるCaptionの件数を表します。

## 関連ドキュメント

- [BATCH LIST](batch-list.md) — Caption の追加、一括生成、バッチファイルの読み書き
- [BATCH ITEM](batch-item.md) — Take の再生成、Caption の削除などの個別操作
- [日本語の発音編集](japanese-pronunciation.md) — 読み・アクセント・アクセント句の表記ルール
