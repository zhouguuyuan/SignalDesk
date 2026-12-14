from sqlalchemy import select
from backend.db import db_session
from backend.models import Source,Article

def test_vector_model_namespace(postgres):
    with db_session() as s:
        s.add(Source(id='fixture',name='Test source',kind='rss',url='https://example.org/feed'))
        s.flush()
        s.add_all([
            Article(source_id='fixture',url='https://example.org/a',title='A',content_hash='a',embedding=[1,0],embedding_model='fixture2'),
            Article(source_id='fixture',url='https://example.org/b',title='B',content_hash='b',embedding=[0,1],embedding_model='fixture2'),
            Article(source_id='fixture',url='https://example.org/c',title='C',content_hash='c',embedding=[1,0,0],embedding_model='fixture3')])
    with db_session() as s:
        found=s.scalars(select(Article).where(Article.embedding_model=='fixture2')
            .order_by(Article.embedding.cosine_distance([1,0]))).all()
        assert [a.title for a in found]==['A','B']
