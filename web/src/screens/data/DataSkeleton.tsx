import { common } from '../../messages';

/** 사진과 이름표를 불러오는 동안의 자리. 실제 화면과 같은 배치라 다 불러와도 화면이 튀지 않는다. */
export function DataSkeleton() {
  return (
    <section className="screen" aria-busy="true">
      <div>
        <div className="sk sk-line" style={{ width: 140 }} />
        <div className="sk sk-title" />
        <div className="sk sk-line" style={{ width: '50%' }} />
      </div>
      <div className="sk sk-block" style={{ height: 72 }} />
      <div className="s2-grid">
        <div className="bins">
          {[0, 1].map((b) => (
            <div key={b} className="bin">
              <div className="sk sk-line" style={{ width: 120, marginBottom: 12 }} />
              <div className="grid">
                {Array.from({ length: b ? 8 : 16 }, (_, i) => (
                  <div key={i} className="sk thumb-sk" />
                ))}
              </div>
            </div>
          ))}
        </div>
        <div className="side">
          <div className="sk sk-block" style={{ height: 160 }} />
        </div>
      </div>
      <p className="sr" role="status">
        {common.loading}
      </p>
    </section>
  );
}
