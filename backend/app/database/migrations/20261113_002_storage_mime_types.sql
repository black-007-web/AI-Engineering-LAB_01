
update storage.buckets
set
    file_size_limit = 10485760,
    allowed_mime_types = array[
        'application/pdf',
        'text/plain',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'text/csv',
        'application/csv',
        'application/vnd.ms-excel',
        'image/png',
        'image/jpeg',
        'image/webp',
        'image/tiff',
        'application/json',
        'text/json',
        'application/xml',
        'text/xml',
        'text/html'
    ]
where id = 'knowledge-documents';
